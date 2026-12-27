// host_posix.h -- what the Linux build uses where the Windows one has structured exceptions (Donut Stream).
//
// Windows guards a read or a call into the game with __try / __except. Here one SIGSEGV / SIGBUS / SIGFPE / SIGILL
// handler jumps back to the innermost guard of the faulting thread, on a signal stack of its own so that running out
// of stack can be reported too. Without a guard the signal goes on to its default action.
#pragma once
#if !defined(_WIN32)

#include <cstddef>
#include <condition_variable>
#include <cstdint>
#include <functional>
#include <mutex>
#include <string>
#include <vector>

namespace arc {

struct HostFault {
  int signal = 0;
  uint64_t address = 0;     // what was touched
  uint64_t pc = 0;          // the host instruction that touched it
  const char* kind = "";    // read, write or execute; empty when it was not a memory access
  uint64_t frames[24] = {};
  unsigned frame_count = 0;
};

// Every thread that runs game code calls this once; it gives the thread its signal stack. The handlers are installed
// by the first call.
void HostFaultThreadInit();

// Runs fn(arg). False when it faulted; *fault then says how. Destructors of the frames in between do not run, as with
// __except around C code.
bool HostGuardedCall(void (*fn)(void*), void* arg, HostFault* fault);

// "libm.so.6+0x1234" or "arc_boot+0x1234 (name)" for a host address.
size_t HostDescribe(uint64_t pc, char* out, size_t size);

// One long-lived thread with a stack of its own size (address space; pages arrive as they are used), which does one
// job at a time. Run waits for the job; if it takes long, pump is called now and then, for the window's events.
class HostWorker {
 public:
  bool Start(size_t stack);
  bool started() const { return started_; }
  void Run(const std::function<void()>& job, void (*pump)());

 private:
  void Loop();
  bool started_ = false;
  std::mutex mu_;
  std::condition_variable go_, done_;
  const std::function<void()>* job_ = nullptr;
};

// Starts a program found on PATH, without a shell; its standard output is read from *out_fd. -1 when it cannot be
// started. The caller closes the descriptor and waits for the process.
int HostSpawn(std::vector<std::string> args, int* out_fd);

// SHA-256 of a file as lower-case hex, empty when it cannot be read.
std::string HostFileSha256(const char* path);

}  // namespace arc

#endif
