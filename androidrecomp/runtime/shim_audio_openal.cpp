// shim_audio_openal.cpp -- the game's OpenAL calls on Linux: handed to OpenAL Soft (Donut Stream).
//
// shim_audio.cpp implements these names on XAudio2 because Windows has no OpenAL. Linux does, so the calls go
// straight through. They still take the guest register file, because several take floats, which arrive in the ARM
// float registers. Two things are kept from the Windows version:
//   * position, direction, velocity and the distance settings are remembered and read back but never reach the
//     device: the game is 2D and works out its own volumes from them, so applying them again would do it twice;
//   * a volume that is not a number is ignored.
#if !defined(_WIN32)

#include <AL/al.h>
#include <AL/alc.h>

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <map>
#include <mutex>
#include <utility>

#include "arm64_context.h"
#include "shim.h"

namespace arc {
namespace {

std::mutex g_mu;  // only for the maps below; OpenAL Soft locks itself
std::map<std::pair<ALuint, int>, float> g_float;
std::map<std::pair<ALuint, int>, ALfloat[3]> g_vec;  // source 0 is the listener
float g_listener_gain = 1.0f;
bool g_muted = false;

template <typename T>
T* Ptr(Arm64Ctx* c, int n) { return reinterpret_cast<T*>(static_cast<uintptr_t>(c->x[n])); }
ALuint U(Arm64Ctx* c, int n) { return static_cast<ALuint>(c->x[n]); }
int I(Arm64Ctx* c, int n) { return static_cast<int>(c->x[n]); }
float F(Arm64Ctx* c, int n) { return ARC_S_R(c, n); }
void Ret(Arm64Ctx* c, uint64_t v) { c->x[0] = v; }
void Ret(Arm64Ctx* c, const void* p) { c->x[0] = reinterpret_cast<uint64_t>(p); }

bool Silent() {
  static const bool s = [] { const char* e = getenv("ARC_AUDIO_SILENT"); return e && *e == '1'; }();
  return s;
}
void ApplyListener() { alListenerf(AL_GAIN, g_muted || Silent() ? 0.0f : g_listener_gain); }

bool IsVector(int p) { return p == AL_POSITION || p == AL_VELOCITY || p == AL_DIRECTION; }
// Kept here and not sent on.
bool IsDistance(int p) {
  return p == AL_REFERENCE_DISTANCE || p == AL_ROLLOFF_FACTOR || p == AL_MAX_DISTANCE || p == AL_CONE_INNER_ANGLE ||
         p == AL_CONE_OUTER_ANGLE || p == AL_CONE_OUTER_GAIN;
}
float DistanceDefault(int p) {
  switch (p) {
    case AL_REFERENCE_DISTANCE: case AL_ROLLOFF_FACTOR: return 1.0f;
    case AL_MAX_DISTANCE: return std::numeric_limits<float>::max();
    case AL_CONE_INNER_ANGLE: case AL_CONE_OUTER_ANGLE: return 360.0f;
    default: return 0.0f;
  }
}
void Forget(ALuint source) {
  std::lock_guard<std::mutex> held(g_mu);
  for (auto it = g_float.begin(); it != g_float.end();) it = it->first.first == source ? g_float.erase(it) : std::next(it);
  for (auto it = g_vec.begin(); it != g_vec.end();) it = it->first.first == source ? g_vec.erase(it) : std::next(it);
}
void Keep3(ALuint who, int param, float x, float y, float z) {
  std::lock_guard<std::mutex> held(g_mu);
  auto& v = g_vec[{who, param}];
  v[0] = x, v[1] = y, v[2] = z;
}
void Read3(ALuint who, int param, float* x, float* y, float* z) {
  std::lock_guard<std::mutex> held(g_mu);
  auto it = g_vec.find({who, param});
  const bool have = it != g_vec.end();
  if (x) *x = have ? it->second[0] : 0.0f;
  if (y) *y = have ? it->second[1] : 0.0f;
  if (z) *z = have ? it->second[2] : 0.0f;
}
float ReadDistance(ALuint source, int param) {
  std::lock_guard<std::mutex> held(g_mu);
  auto it = g_float.find({source, param});
  return it != g_float.end() ? it->second : DistanceDefault(param);
}

// --- the device ---
void AlcOpenDevice(Arm64Ctx* c) {
  ALCdevice* d = alcOpenDevice(nullptr);  // the default one, whatever Android name the game asked for
  fprintf(stderr, "[audio] OpenAL device: %s\n", d ? alcGetString(d, ALC_DEVICE_SPECIFIER) : "none (the game is silent)");
  Ret(c, d);
}
void AlcCloseDevice(Arm64Ctx* c) { Ret(c, alcCloseDevice(Ptr<ALCdevice>(c, 0))); }
void AlcCreateContext(Arm64Ctx* c) {
  ALCdevice* d = Ptr<ALCdevice>(c, 0);
  Ret(c, d ? alcCreateContext(d, Ptr<const ALCint>(c, 1)) : nullptr);
}
void AlcMakeContextCurrent(Arm64Ctx* c) {
  const ALCboolean ok = alcMakeContextCurrent(Ptr<ALCcontext>(c, 0));
  if (ok && c->x[0]) {
    alDistanceModel(AL_NONE);
    ApplyListener();
  }
  Ret(c, ok);
}
void AlcGetCurrentContext(Arm64Ctx* c) { Ret(c, alcGetCurrentContext()); }
void AlcGetContextsDevice(Arm64Ctx* c) { Ret(c, c->x[0] ? alcGetContextsDevice(Ptr<ALCcontext>(c, 0)) : nullptr); }
void AlcDestroyContext(Arm64Ctx* c) { alcDestroyContext(Ptr<ALCcontext>(c, 0)); }
void AlcProcessContext(Arm64Ctx* c) { alcProcessContext(Ptr<ALCcontext>(c, 0)); }
void AlcSuspendContext(Arm64Ctx* c) { alcSuspendContext(Ptr<ALCcontext>(c, 0)); }
void AlcGetError(Arm64Ctx* c) { Ret(c, static_cast<uint64_t>(alcGetError(Ptr<ALCdevice>(c, 0)))); }
void AlcGetString(Arm64Ctx* c) {
  const ALCchar* s = alcGetString(Ptr<ALCdevice>(c, 0), I(c, 1));
  Ret(c, s ? s : "");
}
void AlGetError(Arm64Ctx* c) { Ret(c, static_cast<uint64_t>(alGetError())); }
void AlGetString(Arm64Ctx* c) {
  const ALchar* s = alGetString(I(c, 0));
  Ret(c, s ? s : "");
}
void AlDistanceModel(Arm64Ctx*) {}

// --- buffers ---
void AlGenBuffers(Arm64Ctx* c) { alGenBuffers(I(c, 0), Ptr<ALuint>(c, 1)); }
void AlDeleteBuffers(Arm64Ctx* c) { alDeleteBuffers(I(c, 0), Ptr<const ALuint>(c, 1)); }
void AlBufferData(Arm64Ctx* c) { alBufferData(U(c, 0), I(c, 1), Ptr<const void>(c, 2), I(c, 3), I(c, 4)); }

// --- sources ---
void AlGenSources(Arm64Ctx* c) { alGenSources(I(c, 0), Ptr<ALuint>(c, 1)); }
void AlDeleteSources(Arm64Ctx* c) {
  const ALuint* ids = Ptr<const ALuint>(c, 1);
  for (int i = 0; ids && i < I(c, 0); ++i) Forget(ids[i]);
  alDeleteSources(I(c, 0), ids);
}
void AlSourcef(Arm64Ctx* c) {
  const int p = I(c, 1);
  const float v = F(c, 0);
  if (IsDistance(p)) {
    std::lock_guard<std::mutex> held(g_mu);
    g_float[{U(c, 0), p}] = v;
    return;
  }
  if (p == AL_GAIN && !(v >= 0.0f)) return;
  alSourcef(U(c, 0), p, v);
}
void AlSource3f(Arm64Ctx* c) {
  if (IsVector(I(c, 1))) Keep3(U(c, 0), I(c, 1), F(c, 0), F(c, 1), F(c, 2));
  else alSource3f(U(c, 0), I(c, 1), F(c, 0), F(c, 1), F(c, 2));
}
void AlSourcei(Arm64Ctx* c) { alSourcei(U(c, 0), I(c, 1), I(c, 2)); }
void AlGetSourcef(Arm64Ctx* c) {
  float* out = Ptr<float>(c, 2);
  if (!out) return;
  if (IsDistance(I(c, 1))) *out = ReadDistance(U(c, 0), I(c, 1));
  else alGetSourcef(U(c, 0), I(c, 1), out);
}
void AlGetSourcefv(Arm64Ctx* c) {
  float* out = Ptr<float>(c, 2);
  if (!out) return;
  const int p = I(c, 1);
  if (IsVector(p)) Read3(U(c, 0), p, out, out + 1, out + 2);
  else if (IsDistance(p)) *out = ReadDistance(U(c, 0), p);
  else alGetSourcefv(U(c, 0), p, out);
}
void AlGetSourcei(Arm64Ctx* c) {
  if (ALint* out = Ptr<ALint>(c, 2)) alGetSourcei(U(c, 0), I(c, 1), out);
}
void AlSourcePlay(Arm64Ctx* c) { alSourcePlay(U(c, 0)); }
void AlSourcePause(Arm64Ctx* c) { alSourcePause(U(c, 0)); }
void AlSourceStop(Arm64Ctx* c) { alSourceStop(U(c, 0)); }
void AlSourceRewind(Arm64Ctx* c) { alSourceRewind(U(c, 0)); }
void AlSourceQueueBuffers(Arm64Ctx* c) { alSourceQueueBuffers(U(c, 0), I(c, 1), Ptr<const ALuint>(c, 2)); }
void AlSourceUnqueueBuffers(Arm64Ctx* c) { alSourceUnqueueBuffers(U(c, 0), I(c, 1), Ptr<ALuint>(c, 2)); }

// --- the listener ---
void AlListenerf(Arm64Ctx* c) {
  const float v = F(c, 0);
  if (I(c, 0) != AL_GAIN || !(v >= 0.0f)) return;
  g_listener_gain = v;
  ApplyListener();
}
void AlListener3f(Arm64Ctx* c) { Keep3(0, I(c, 0), F(c, 0), F(c, 1), F(c, 2)); }
void AlListenerfv(Arm64Ctx* c) {
  const float* v = Ptr<const float>(c, 1);
  if (v && IsVector(I(c, 0))) Keep3(0, I(c, 0), v[0], v[1], v[2]);
}
void AlGetListener3f(Arm64Ctx* c) { Read3(0, I(c, 0), Ptr<float>(c, 1), Ptr<float>(c, 2), Ptr<float>(c, 3)); }

struct Entry {
  const char* name;
  ArcCtxFn fn;
};
const Entry kTable[] = {
    {"alcOpenDevice", &AlcOpenDevice},
    {"alcCloseDevice", &AlcCloseDevice},
    {"alcCreateContext", &AlcCreateContext},
    {"alcMakeContextCurrent", &AlcMakeContextCurrent},
    {"alcGetCurrentContext", &AlcGetCurrentContext},
    {"alcGetContextsDevice", &AlcGetContextsDevice},
    {"alcDestroyContext", &AlcDestroyContext},
    {"alcProcessContext", &AlcProcessContext},
    {"alcSuspendContext", &AlcSuspendContext},
    {"alcGetError", &AlcGetError},
    {"alcGetString", &AlcGetString},
    {"alGetError", &AlGetError},
    {"alGetString", &AlGetString},
    {"alDistanceModel", &AlDistanceModel},
    {"alGenBuffers", &AlGenBuffers},
    {"alDeleteBuffers", &AlDeleteBuffers},
    {"alBufferData", &AlBufferData},
    {"alGenSources", &AlGenSources},
    {"alDeleteSources", &AlDeleteSources},
    {"alSourcef", &AlSourcef},
    {"alSource3f", &AlSource3f},
    {"alSourcei", &AlSourcei},
    {"alGetSourcef", &AlGetSourcef},
    {"alGetSourcefv", &AlGetSourcefv},
    {"alGetSourcei", &AlGetSourcei},
    {"alSourcePlay", &AlSourcePlay},
    {"alSourcePause", &AlSourcePause},
    {"alSourceStop", &AlSourceStop},
    {"alSourceRewind", &AlSourceRewind},
    {"alSourceQueueBuffers", &AlSourceQueueBuffers},
    {"alSourceUnqueueBuffers", &AlSourceUnqueueBuffers},
    {"alListenerf", &AlListenerf},
    {"alListener3f", &AlListener3f},
    {"alListenerfv", &AlListenerfv},
    {"alGetListener3f", &AlGetListener3f},
};

}  // namespace

void ShimAudioReport(FILE* out) {
  fprintf(out, "[audio] listener gain %g (muted %d)\n", g_listener_gain, g_muted ? 1 : 0);
}

void ShimAudioMute() {
  g_muted = true;
  if (alcGetCurrentContext()) ApplyListener();
}

uint64_t ShimResolveAudio(const char* name) {
  const char* off = getenv("ARC_NO_AUDIO");
  if (off && *off && *off != '0') return 0;
  if (name[0] != 'a' || name[1] != 'l') return 0;
  for (const Entry& e : kTable) {
    if (strcmp(e.name, name) != 0) continue;
    const uint64_t at = reinterpret_cast<uint64_t>(e.fn);
    arc_register_ctx_native(at, e.name, e.fn);
    return at;
  }
  return 0;
}

}  // namespace arc
#endif
