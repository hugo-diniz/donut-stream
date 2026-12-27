// video_ffmpeg.cpp -- the cutscene player on Linux (Donut Stream). See video.h.
//
// The ffmpeg program decodes: one process writes the pictures to a pipe at a fixed size and rate, another the whole
// sound track, which SDL plays. Running the program instead of linking its libraries keeps one build working across
// distributions, whose library versions differ. Without ffmpeg, Open fails and the game is told the video has ended.
#if !defined(_WIN32)
#include "video.h"

#include "host_posix.h"

#include <SDL.h>
#include <signal.h>
#include <sys/wait.h>
#include <unistd.h>

#include <cerrno>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>

namespace arc {
namespace {

constexpr int kWidth = 1280, kHeight = 720, kFps = 30, kRate = 48000, kChannels = 2;

struct Child {
  pid_t pid = -1;
  int fd = -1;

  bool Start(std::vector<std::string> args) { return (pid = HostSpawn(std::move(args), &fd)) > 0; }
  // All n bytes, or false at the end.
  bool Read(uint8_t* to, size_t n) {
    while (n) {
      const ssize_t got = read(fd, to, n);
      if (got < 0 && errno == EINTR) continue;
      if (got <= 0) return false;
      to += got;
      n -= static_cast<size_t>(got);
    }
    return true;
  }
  void Stop() {
    if (fd >= 0) close(fd);
    fd = -1;
    if (pid > 0) {
      kill(pid, SIGKILL);  // a child this player started
      waitpid(pid, nullptr, 0);
    }
    pid = -1;
  }
};

std::vector<std::string> Command(const std::string& path) {
  return {"ffmpeg", "-nostdin", "-loglevel", "error", "-i", "file:" + path};
}

}  // namespace

struct VideoPlayer::Impl {
  Child video;
  SDL_AudioDeviceID audio = 0;
  std::vector<uint8_t> next;
  bool have_next = false, ended = false, started = false;
  long shown = 0;  // frames taken from the pipe
  std::chrono::steady_clock::time_point t0;

  void Close() {
    video.Stop();
    if (audio) SDL_CloseAudioDevice(audio);
    audio = 0;
  }
  ~Impl() { Close(); }
};

VideoPlayer::VideoPlayer() : impl_(new Impl) {}
VideoPlayer::~VideoPlayer() { Stop(); }

bool VideoPlayer::Open(const std::string& path, std::string* err) {
  Stop();
  impl_.reset(new Impl);
  Impl& m = *impl_;
  width_ = kWidth;
  height_ = kHeight;
  m.next.resize(static_cast<size_t>(kWidth) * kHeight * 4);
  frame_.assign(m.next.size(), 0);

  auto cmd = Command(path);
  char filter[160];
  snprintf(filter, sizeof filter, "fps=%d,scale=%d:%d:force_original_aspect_ratio=decrease,pad=%d:%d:-1:-1", kFps,
           kWidth, kHeight, kWidth, kHeight);
  for (const char* a : {"-map", "0:v:0", "-vf", static_cast<const char*>(filter), "-f", "rawvideo", "-pix_fmt", "bgra", "pipe:1"}) cmd.push_back(a);
  if (!m.video.Start(cmd)) {
    if (err) *err = "ffmpeg is not installed";
    return false;
  }
  m.have_next = m.video.Read(m.next.data(), m.next.size());
  if (!m.have_next) {
    m.Close();
    if (err) *err = "ffmpeg could not decode the file (is an H.264 decoder installed?)";
    return false;
  }

  // The sound, whole: a minute of it is some megabytes. A file without any plays in silence.
  std::vector<uint8_t> pcm;
  Child sound;
  cmd = Command(path);
  for (const char* a : {"-map", "0:a:0?", "-f", "s16le", "-ar", "48000", "-ac", "2", "pipe:1"}) cmd.push_back(a);
  const char* silent = getenv("ARC_AUDIO_SILENT");
  if (!(silent && *silent == '1') && sound.Start(cmd)) {
    uint8_t buf[65536];
    for (ssize_t n; (n = read(sound.fd, buf, sizeof buf)) > 0 || (n < 0 && errno == EINTR);)
      if (n > 0) pcm.insert(pcm.end(), buf, buf + n);
    sound.Stop();
  }
  if (!pcm.empty() && SDL_InitSubSystem(SDL_INIT_AUDIO) == 0) {
    float volume = 1.0f;
    if (const char* v = getenv("ARC_VIDEO_VOLUME")) volume = static_cast<float>(atof(v));
    if (volume >= 0.0f && volume < 1.0f)
      for (size_t i = 0; i + 1 < pcm.size(); i += 2) {
        int16_t s;
        memcpy(&s, &pcm[i], 2);
        s = static_cast<int16_t>(s * volume);
        memcpy(&pcm[i], &s, 2);
      }
    SDL_AudioSpec want{};
    want.freq = kRate;
    want.format = AUDIO_S16LSB;
    want.channels = kChannels;
    want.samples = 1024;
    m.audio = SDL_OpenAudioDevice(nullptr, 0, &want, nullptr, 0);
    if (m.audio) SDL_QueueAudio(m.audio, pcm.data(), static_cast<Uint32>(pcm.size()));
  }
  duration_ = static_cast<double>(pcm.size()) / (kRate * kChannels * 2);
  fprintf(stderr, "[video] opened %s: sound %s, %.1f s\n", path.c_str(), m.audio ? "yes" : "none", duration_);
  return true;
}

double VideoPlayer::position() const {
  const Impl& m = *impl_;
  return m.started ? std::chrono::duration<double>(std::chrono::steady_clock::now() - m.t0).count() : 0;
}

bool VideoPlayer::Update(bool* fresh) {
  Impl& m = *impl_;
  if (fresh) *fresh = false;
  if (m.video.fd < 0) return false;
  if (!m.started) {
    m.started = true;
    m.t0 = std::chrono::steady_clock::now();
    if (m.audio) SDL_PauseAudioDevice(m.audio, 0);
  }
  const long due = static_cast<long>(position() * kFps);
  while (m.have_next && m.shown <= due) {
    frame_.swap(m.next);
    ++m.shown;
    if (fresh) *fresh = true;
    m.have_next = m.video.Read(m.next.data(), m.next.size());
  }
  if (m.have_next) return true;
  // The last picture stays up for its own time, and until the sound is out.
  return m.shown > due || (m.audio && SDL_GetQueuedAudioSize(m.audio) > 0 && position() < duration_ + 1.0);
}

void VideoPlayer::Stop() {
  if (impl_) impl_->Close();
}

}  // namespace arc
#endif
