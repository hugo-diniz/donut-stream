// host_posix.cpp -- see host_posix.h.
#if !defined(_WIN32)
#include "host_posix.h"

#include <cxxabi.h>
#include <dlfcn.h>
#include <execinfo.h>
#include <fcntl.h>
#include <pthread.h>
#include <setjmp.h>
#include <signal.h>
#include <spawn.h>
#include <sys/mman.h>
#include <ucontext.h>
#include <unistd.h>

#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>

#include "shim.h"

extern char** environ;

namespace arc {
namespace {

struct Guard {
  sigjmp_buf back;
  HostFault* fault;  // null for a memory probe, which only wants to know that it failed
  Guard* outer;
  explicit Guard(HostFault* f);
  ~Guard();
};
// volatile: only the signal handler reads it, which the compiler cannot see, and it left out the store otherwise.
thread_local Guard* volatile t_guard = nullptr;
Guard::Guard(HostFault* f) : fault(f), outer(t_guard) {}
Guard::~Guard() { t_guard = outer; }  // also when an exception passes through

constexpr int kSignals[] = {SIGSEGV, SIGBUS, SIGFPE, SIGILL};

void OnFault(int sig, siginfo_t* info, void* context) {
  Guard* const g = t_guard;
  // Sent by another process (kill -SEGV) or nobody to answer it: the default action, on return.
  if (!g || info->si_code <= 0) {
    signal(sig, SIG_DFL);
    if (info->si_code <= 0) raise(sig);
    return;
  }
  if (HostFault* const f = g->fault) {
    const auto* uc = static_cast<const ucontext_t*>(context);
    f->signal = sig;
    f->address = reinterpret_cast<uint64_t>(info->si_addr);
    f->kind = "";
#if defined(__x86_64__)
    f->pc = static_cast<uint64_t>(uc->uc_mcontext.gregs[REG_RIP]);
    if (sig == SIGSEGV || sig == SIGBUS) {
      const auto bits = uc->uc_mcontext.gregs[REG_ERR];  // the page fault's error code
      f->kind = (bits & 16) ? "execute" : (bits & 2) ? "write" : "read";
    }
#endif
    void* at[24];
    // Loaded and called once in HostFaultThreadInit, so that this does not allocate here.
    const int n = backtrace(at, 24);
    f->frame_count = 0;
    bool below = false;  // the handler's own frames come first
    for (int i = 0; i < n; ++i) {
      const uint64_t pc = reinterpret_cast<uint64_t>(at[i]);
      if (pc == f->pc) below = true;
      if (below) f->frames[f->frame_count++] = pc;
    }
    if (!f->frame_count) f->frames[f->frame_count++] = f->pc;
  }
  t_guard = g->outer;
  siglongjmp(g->back, 1);  // SA_NODEFER: the signal is not blocked, so there is no mask to put back
}

struct AltStack {
  void* memory = nullptr;
  static constexpr size_t kSize = 256u << 10;
  ~AltStack() {
    if (!memory) return;
    stack_t off{};
    off.ss_flags = SS_DISABLE;
    sigaltstack(&off, nullptr);
    munmap(memory, kSize);
  }
};
thread_local AltStack t_alt;

// Never inlined, so the reads stay between the sigsetjmp and the guard's end.
__attribute__((noinline)) void TouchPages(uintptr_t first, uintptr_t last) {
  for (uintptr_t at = first;;) {
    (void)*reinterpret_cast<const volatile char*>(at);
    if ((at >> 12) == (last >> 12)) return;
    at = ((at >> 12) + 1) << 12;
  }
}

}  // namespace

void HostFaultThreadInit() {
  static const bool installed = [] {
    void* warm[4];
    backtrace(warm, 4);
    struct sigaction sa;
    memset(&sa, 0, sizeof sa);
    sa.sa_sigaction = &OnFault;
    sa.sa_flags = SA_SIGINFO | SA_ONSTACK | SA_NODEFER;
    sigemptyset(&sa.sa_mask);
    for (int s : kSignals) sigaction(s, &sa, nullptr);
    signal(SIGPIPE, SIG_IGN);  // a server that hangs up is an error from send(), as on Windows
    return true;
  }();
  (void)installed;
  if (t_alt.memory) return;
  void* p = mmap(nullptr, AltStack::kSize, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
  if (p == MAP_FAILED) return;
  stack_t ss{};
  ss.ss_sp = p;
  ss.ss_size = AltStack::kSize;
  if (sigaltstack(&ss, nullptr) == 0) t_alt.memory = p;
  else munmap(p, AltStack::kSize);
}

__attribute__((noinline)) bool HostGuardedCall(void (*fn)(void*), void* arg, HostFault* fault) {
  Guard g(fault);
  if (sigsetjmp(g.back, 0) != 0) return false;  // the handler has already taken the guard off
  t_guard = &g;
  fn(arg);
  return true;
}

__attribute__((noinline)) bool TouchReadable(uint64_t first, uint64_t last) {
  if (first < 0x10000 || last >= 0x7ffffffff000ull || last < first) return false;
  Guard g(nullptr);
  if (sigsetjmp(g.back, 0) != 0) return false;
  t_guard = &g;
  TouchPages(first, last);
  return true;
}

void ShimCheckReadGuard() {
  char* p = static_cast<char*>(mmap(nullptr, 0x2000, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0));
  if (p == MAP_FAILED) return;
  mprotect(p + 0x1000, 0x1000, PROT_NONE);
  const uint64_t a = reinterpret_cast<uint64_t>(p);
  const bool good = TouchReadable(a, a + 0xfff) && !TouchReadable(a + 0x800, a + 0x1000) &&
                    !TouchReadable(a + 0x1000, a + 0x1001) && TouchReadable(a, a);
  munmap(p, 0x2000);
  fprintf(stderr, "[boot] guarded memory reads: %s\n", good ? "ok" : "WRONG ANSWER");
}

size_t HostDescribe(uint64_t pc, char* out, size_t size) {
  Dl_info info{};
  if (!size) return 0;
  out[0] = 0;
  if (!pc || !dladdr(reinterpret_cast<void*>(pc), &info) || !info.dli_fname) return 0;
  const char* slash = strrchr(info.dli_fname, '/');
  const char* file = slash ? slash + 1 : info.dli_fname;
  const unsigned long long off = pc - reinterpret_cast<uint64_t>(info.dli_fbase);
  int n;
  if (info.dli_sname) {
    int status = 0;
    char* plain = abi::__cxa_demangle(info.dli_sname, nullptr, nullptr, &status);
    n = snprintf(out, size, "%s+%#llx (%s)", file, off, plain ? plain : info.dli_sname);
    free(plain);
  } else {
    n = snprintf(out, size, "%s+%#llx", file, off);
  }
  return n < 0 ? 0 : static_cast<size_t>(n);
}

bool HostWorker::Start(size_t stack) {
  if (started_) return true;
  pthread_attr_t attr;
  pthread_attr_init(&attr);
  pthread_attr_setstacksize(&attr, stack);
  pthread_t t;
  const int err = pthread_create(
      &t, &attr,
      [](void* p) -> void* {
        static_cast<HostWorker*>(p)->Loop();
        return nullptr;
      },
      this);
  pthread_attr_destroy(&attr);
  if (err) {
    fprintf(stderr, "[boot] no thread with a %zu MB stack (%s): using the main one\n", stack >> 20, strerror(err));
    return false;
  }
  pthread_detach(t);
  return started_ = true;
}

void HostWorker::Loop() {
  HostFaultThreadInit();
  std::unique_lock<std::mutex> held(mu_);
  for (;;) {
    go_.wait(held, [&] { return job_ != nullptr; });
    held.unlock();
    (*job_)();
    held.lock();
    job_ = nullptr;
    done_.notify_one();
  }
}

void HostWorker::Run(const std::function<void()>& job, void (*pump)()) {
  std::unique_lock<std::mutex> held(mu_);
  job_ = &job;
  go_.notify_one();
  while (!done_.wait_for(held, std::chrono::milliseconds(100), [&] { return job_ == nullptr; })) {
    if (!pump) continue;
    held.unlock();
    pump();
    held.lock();
  }
}

int HostSpawn(std::vector<std::string> args, int* out_fd) {
  int p[2];
  if (pipe2(p, O_CLOEXEC) != 0) return -1;
  posix_spawn_file_actions_t fa;
  posix_spawn_file_actions_init(&fa);
  posix_spawn_file_actions_addopen(&fa, 0, "/dev/null", O_RDONLY, 0);
  posix_spawn_file_actions_adddup2(&fa, p[1], 1);
  std::vector<char*> argv;
  for (auto& a : args) argv.push_back(a.data());
  argv.push_back(nullptr);
  pid_t pid = -1;
  const int rc = posix_spawnp(&pid, argv[0], &fa, nullptr, argv.data(), environ);
  posix_spawn_file_actions_destroy(&fa);
  close(p[1]);
  if (rc != 0) {
    close(p[0]);
    return -1;
  }
  *out_fd = p[0];
  return pid;
}

std::string HostFileSha256(const char* path) {
  static constexpr uint32_t k[64] = {
      0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
      0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
      0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
      0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
      0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
      0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
      0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
      0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};
  FILE* f = fopen(path, "rb");
  if (!f) return {};
  uint32_t h[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
  auto rot = [](uint32_t v, int n) { return v >> n | v << (32 - n); };
  auto block = [&](const uint8_t* b) {
    uint32_t w[64], v[8];
    for (int i = 0; i < 16; ++i)
      w[i] = uint32_t(b[4 * i]) << 24 | uint32_t(b[4 * i + 1]) << 16 | uint32_t(b[4 * i + 2]) << 8 | b[4 * i + 3];
    for (int i = 16; i < 64; ++i)
      w[i] = w[i - 16] + (rot(w[i - 15], 7) ^ rot(w[i - 15], 18) ^ w[i - 15] >> 3) + w[i - 7] +
             (rot(w[i - 2], 17) ^ rot(w[i - 2], 19) ^ w[i - 2] >> 10);
    memcpy(v, h, sizeof v);
    for (int i = 0; i < 64; ++i) {
      const uint32_t a = v[7] + (rot(v[4], 6) ^ rot(v[4], 11) ^ rot(v[4], 25)) + ((v[4] & v[5]) ^ (~v[4] & v[6])) +
                         k[i] + w[i];
      const uint32_t c = (rot(v[0], 2) ^ rot(v[0], 13) ^ rot(v[0], 22)) + ((v[0] & v[1]) ^ (v[0] & v[2]) ^ (v[1] & v[2]));
      memmove(v + 1, v, 7 * sizeof *v);
      v[4] += a;
      v[0] = a + c;
    }
    for (int i = 0; i < 8; ++i) h[i] += v[i];
  };
  std::vector<uint8_t> buf(1 << 20);
  uint64_t total = 0;
  size_t n;
  while ((n = fread(buf.data(), 1, buf.size(), f)) == buf.size()) {
    for (size_t i = 0; i < n; i += 64) block(&buf[i]);
    total += n;
  }
  const bool ok = !ferror(f);
  fclose(f);
  if (!ok) return {};
  total += n;
  buf.resize(n);
  buf.push_back(0x80);
  while (buf.size() % 64 != 56) buf.push_back(0);
  for (int i = 7; i >= 0; --i) buf.push_back(static_cast<uint8_t>(total * 8 >> (8 * i)));
  for (size_t i = 0; i < buf.size(); i += 64) block(&buf[i]);
  char hex[65];
  for (int i = 0; i < 8; ++i) snprintf(hex + 8 * i, 9, "%08x", h[i]);
  return hex;
}

}  // namespace arc
#endif
