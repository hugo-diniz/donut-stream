/* guest.c -- a stand-in for the game: a small arm64 Android library that uses what the game uses, so that the Linux
 * build can be tested without any game file. linux/test/run.py compiles, converts, builds and runs it.
 * Each check prints "guest: NAME ok" or "guest: NAME FAILED". */
typedef unsigned long size_t;
typedef long ssize_t;
typedef unsigned int u32;
typedef unsigned long u64;

int printf(const char*, ...);
int snprintf(char*, size_t, const char*, ...);
int sscanf(const char*, const char*, ...);
int strcmp(const char*, const char*);
void* memset(void*, int, size_t);
void* malloc(size_t);
void free(void*);
int* __errno(void);
int strerror_r(int, char*, size_t);
int open(const char*, int, ...);
ssize_t read(int, void*, size_t);
ssize_t write(int, const void*, size_t);
int close(int);
int fcntl(int, int, ...);
int unlink(const char*);
void* mmap(void*, size_t, int, int, int, long);
int munmap(void*, size_t);
int socket(int, int, int);
int connect(int, const void*, u32);
ssize_t send(int, const void*, size_t, int);
ssize_t recv(int, void*, size_t, int);
int poll(void*, u64, int);
ssize_t getrandom(void*, size_t, u32);
int select(int, void*, void*, void*, void*);
int getsockopt(int, int, int, void*, u32*);
int setsockopt(int, int, int, const void*, u32);
int getaddrinfo(const char*, const char*, const void*, void**);
void freeaddrinfo(void*);
char* getenv(const char*);
int atoi(const char*);
char* strstr(const char*, const char*);
int posix_memalign(void**, size_t, size_t);
double pow(double, double);
float powf(float, float);
int pthread_create(u64*, const void*, void* (*)(void*), void*);
int pthread_join(u64, void**);
int pthread_mutex_lock(void*);
int pthread_mutex_unlock(void*);

void glClearColor(float, float, float, float);
void glClear(u32);
void glViewport(int, int, int, int);
u32 glGetError(void);
void glReadPixels(int, int, int, int, u32, u32, void*);
u32 glCreateShader(u32);
void glShaderSource(u32, int, const char* const*, const int*);
void glCompileShader(u32);
void glGetShaderiv(u32, u32, int*);
u32 glCreateProgram(void);
void glAttachShader(u32, u32);
void glBindAttribLocation(u32, u32, const char*);
void glLinkProgram(u32);
void glGetProgramiv(u32, u32, int*);
void glUseProgram(u32);
void glBindBuffer(u32, u32);
void glVertexAttribPointer(u32, int, u32, unsigned char, int, const void*);
void glEnableVertexAttribArray(u32);
void glDrawArrays(u32, int, int);

void* alcOpenDevice(const char*);
void* alcCreateContext(void*, const int*);
char alcMakeContextCurrent(void*);
int alGetError(void);
void alGenBuffers(int, u32*);
void alBufferData(u32, int, const void*, int, int);
void alGenSources(int, u32*);
void alSourcei(u32, int, int);
void alSourcef(u32, int, float);
void alSource3f(u32, int, float, float, float);
void alGetSourcef(u32, int, float*);
void alGetSourcefv(u32, int, float*);
void alGetSourcei(u32, int, int*);
void alSourcePlay(u32);
void alSourceStop(u32);

static void check(const char* name, int good) { printf("guest: %s %s\n", name, good ? "ok" : "FAILED"); }

static int from_constructor;
__attribute__((constructor)) static void at_load(void) { from_constructor = 42; }

int JNI_OnLoad(void* vm, void* reserved) { return 0x00010006; }

static u64 mutex[8];
static volatile int counter;
static void* worker(void* arg) {
  for (int i = 0; i < 10000; ++i) {
    pthread_mutex_lock(mutex);
    ++counter;
    pthread_mutex_unlock(mutex);
  }
  return (void*)((u64)arg + 1);
}
static void* faulty(void* arg) {
  *(volatile int*)0x123 = 1;  /* the thread dies, the process goes on */
  return arg;
}
static int deep(int n) {
  volatile int here = n;  /* small: the game's own stack is a few megabytes; the host's frame is the large one */
  return n ? deep(n - 1) + here - n : 7;
}

void Java_test_init(void* env, void* cls) {
  check("constructor", from_constructor == 42);
  char text[64];
  snprintf(text, sizeof text, "%d %.3f %s %lx", -5, 2.5, "x", 0xabcdef0123ul);
  check("snprintf", strcmp(text, "-5 2.500 x abcdef0123") == 0);
  int a = 0;
  float f = 0;
  sscanf("17 0.25", "%d %f", &a, &f);
  check("sscanf", a == 17 && f == 0.25f);
  check("math", pow(3.0, 2.0) == 9.0 && powf(2.0f, 10.0f) == 1024.0f);

  text[0] = 0;
  check("strerror_r", strerror_r(2, text, sizeof text) == 0 && text[0] != 0);
  check("missing file", open("no-such-file", 0) == -1 && *__errno() == 2);
  const char* const path = "guest-test.tmp";
  int fd = open(path, 01 | 0100 | 01000, 0600);
  int good = fd >= 0 && write(fd, "a\r\nb\032c", 6) == 6 && close(fd) == 0;
  /* arm64's O_NOFOLLOW is x86's O_LARGEFILE and its O_DIRECTORY is x86's O_DIRECT */
  fd = open(path, 0100000);
  good = good && fd >= 0 && read(fd, text, sizeof text) == 6 && text[4] == 032;
  close(fd);
  check("file", good);
  check("O_DIRECTORY on a file", open(path, 040000) == -1);
  unlink(path);

  fd = socket(2, 1, 0);
  good = fd >= 0 && fcntl(fd, 4, 04000) == 0 && (fcntl(fd, 3) & 04000);
  close(fd);
  check("non-blocking socket", good);

  good = 1;  /* 400 GB in all: only passes when munmap gives it back */
  for (int i = 0; i < 400 && good; ++i) {
    char* p = mmap(0, 1ul << 30, 3, 0x22, -1, 0);
    good = p != (char*)-1;
    if (good) p[5] = 1, good = munmap(p, 1ul << 30) == 0;
  }
  check("mmap", good);
  // 1.5 GB in 1 MB blocks, freed at once, as a download does: it has to go back while the leak for the loading is on.
  for (int i = 0; i < 1500; ++i) {
    char* block = malloc(1 << 20);
    for (int k = 0; k < 1 << 20; k += 4096) block[k] = 1;
    free(block);
  }
  char statm[64] = {0};
  long pages = 0;
  fd = open("/proc/self/statm", 0);
  read(fd, statm, sizeof statm - 1);
  char* c = statm;
  while (*c > ' ') ++c;
  for (++c; *c > ' '; ++c) pages = pages * 10 + *c - '0';
  printf("guest: %ld MB in memory\n", pages >> 8);
  check("freed memory goes back", pages > 0 && pages >> 8 < 900);
  u64 dice[2] = {0, 0};
  check("getrandom", getrandom(dice, sizeof dice, 0) == sizeof dice && dice[0] && dice[0] != dice[1]);
  printf("guest: dice %lx\n", dice[0]);
  void* al = 0;
  check("posix_memalign", posix_memalign(&al, 4096, 100) == 0 && ((u64)al & 4095) == 0);
  free(al);

  u64 t[4];
  void* back = 0;
  for (int i = 0; i < 4; ++i) pthread_create(&t[i], 0, worker, (void*)(u64)i);
  good = 1;
  for (int i = 0; i < 4; ++i) pthread_join(t[i], &back), good = good && back == (void*)(u64)(i + 1);
  check("threads", good && counter == 40000);
  pthread_create(&t[0], 0, faulty, 0);
  pthread_join(t[0], 0);
  check("a thread's fault", 1);
  check("deep calls", deep(100000) == 7);
}

/* The way curl does it: a connection that does not block, poll, SO_ERROR, then an HTTP request. */
struct info { int flags, family, type, protocol; u32 length; char* name; unsigned char* address; struct info* next; };
void Java_test_net(void* env, void* cls) {
  struct info hints, *found = 0;
  memset(&hints, 0, sizeof hints);
  hints.family = 2, hints.type = 1;
  int good = getaddrinfo("127.0.0.1", getenv("GUEST_TEST_PORT"), &hints, (void**)&found) == 0 && found &&
             found->family == 2 && found->length == 16 && found->address && found->address[4] == 127;
  check("getaddrinfo", good);
  if (!good) return;
  int fd = socket(2, 1, 6), one = 1, error = -1;
  u32 size = sizeof error;
  setsockopt(fd, 6, 1, &one, sizeof one);
  fcntl(fd, 4, fcntl(fd, 3) | 04000);
  int rc = connect(fd, found->address, found->length);
  check("connect without waiting", rc == 0 || *__errno() == 115 /* EINPROGRESS */);
  freeaddrinfo(found);
  struct { int fd; short want, got; } p = {fd, 4, 0};
  check("poll", poll(&p, 1, 5000) == 1 && (p.got & 4));
  check("SO_ERROR", getsockopt(fd, 1, 4, &error, &size) == 0 && error == 0);
  char text[2048];
  check("nothing to read yet", recv(fd, text, sizeof text, 0) == -1 && *__errno() == 11 /* EAGAIN */);
  static const char ask[] = "GET /probe HTTP/1.0\r\n\r\n";
  check("send", send(fd, ask, sizeof ask - 1, 0x4000 /* MSG_NOSIGNAL */) == sizeof ask - 1);
  int n = 0;
  for (;;) {
    u64 readable[16] = {0};
    long wait[2] = {5, 0};
    readable[fd / 64] |= 1ul << (fd % 64);
    if (select(fd + 1, readable, 0, 0, wait) != 1) break;
    ssize_t got = recv(fd, text + n, sizeof text - 1 - n, 0);
    if (got <= 0) break;
    n += (int)got;
  }
  text[n] = 0;
  check("reply", strstr(text, "donut") != 0);
  close(fd);
}

static u32 source;
void Java_test_sound(void* env, void* cls) {
  void* d = alcOpenDevice(0);
  void* c = alcCreateContext(d, 0);
  check("audio context", d && c && alcMakeContextCurrent(c));
  short* wave = malloc(44100 * 2);
  for (int i = 0; i < 44100; ++i) wave[i] = (i / 50 % 2) ? 3000 : -3000;
  u32 buffer = 0;
  alGenBuffers(1, &buffer);
  alBufferData(buffer, 0x1101, wave, 44100 * 2, 44100);
  free(wave);
  alGenSources(1, &source);
  alSourcei(source, 0x1009, (int)buffer);
  alSourcef(source, 0x100A, 0.25f);
  float zero = 0.0f, v = 0, p[3] = {0, 0, 0};
  alSourcef(source, 0x100A, *(volatile float*)&zero / *(volatile float*)&zero);  /* not a number: ignored */
  alGetSourcef(source, 0x100A, &v);
  check("audio gain", v == 0.25f);
  alSource3f(source, 0x1004, 1.0f, 2.0f, 3.0f);
  alGetSourcefv(source, 0x1004, p);
  check("audio position", p[0] == 1.0f && p[2] == 3.0f);
  alGetSourcef(source, 0x1020, &v);
  check("audio distance", v == 1.0f);
  alSourcePlay(source);
  int state = 0;
  alGetSourcei(source, 0x1010, &state);
  check("audio plays", state == 0x1012 && alGetError() == 0);
}

static u32 compile(u32 kind, const char* text) {
  u32 s = glCreateShader(kind);
  int ok = 0;
  glShaderSource(s, 1, &text, 0);
  glCompileShader(s);
  glGetShaderiv(s, 0x8B81, &ok);
  check(kind == 0x8B31 ? "vertex shader" : "fragment shader", ok);
  return s;
}

static int frame;
void Java_com_bight_android_jni_BGCoreJNIBridge_OGLESRender(void* env, void* cls) {
  static u32 program;
  static const float corners[] = {-0.5f, -0.5f, 0.5f, -0.5f, 0.0f, 0.5f};
  if (!program) {
    int ok = 0;
    program = glCreateProgram();
    glAttachShader(program, compile(0x8B31, "attribute vec2 at; void main() { gl_Position = vec4(at, 0.0, 1.0); }"));
    glAttachShader(program, compile(0x8B30, "precision mediump float;\nvoid main() { gl_FragColor = vec4(1.0, 0.85, 0.1, 1.0); }"));
    glBindAttribLocation(program, 0, "at");
    glLinkProgram(program);
    glGetProgramiv(program, 0x8B82, &ok);
    check("program", ok);
  }
  glViewport(0, 0, 1280, 720);
  glClearColor(0.2f, 0.4f, 0.8f, 1.0f);
  glClear(0x4000);
  glUseProgram(program);
  glBindBuffer(0x8892, 0);
  glVertexAttribPointer(0, 2, 0x1406, 0, 0, corners);
  glEnableVertexAttribArray(0);
  glDrawArrays(4, 0, 3);
  if (frame == 8 && getenv("GUEST_TEST_FAULT")) *(volatile int*)0x456 = 1;
  if (++frame == 5) {
    unsigned char at[4] = {0}, edge[4] = {0};
    glReadPixels(640, 340, 1, 1, 0x1908, 0x1401, at);
    glReadPixels(5, 5, 1, 1, 0x1908, 0x1401, edge);
    printf("guest: centre %d %d %d, corner %d %d %d\n", at[0], at[1], at[2], edge[0], edge[1], edge[2]);
    check("drawing", at[0] > 250 && at[2] < 40 && edge[2] > 200 && glGetError() == 0);
  }
}
