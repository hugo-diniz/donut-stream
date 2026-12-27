// The game's list dialog, answered by a stand-in for kdialog (run.py puts it first on PATH).
#include <SDL.h>

#include <cstdio>

#include "window.h"

int main(int, char**) {
  arc::Window window;
  std::string err;
  if (!window.Open("picker", 640, 360, &err)) return printf("picker FAILED: %s\n", err.c_str()), 1;
  int answer = -1;
  bool good = true;
  for (int want : {3, 1}) {  // the stand-in answers 3 the first time and is cancelled the second: 1 was selected
    window.StartPicker("Month", {"January", "February", "March", "It's \"April\""}, 1);
    answer = -1;
    for (int i = 0; i < 300 && !window.TakePickerDone(&answer); ++i) window.PumpEvents(), SDL_Delay(10);
    good = good && answer == want;
  }
  printf("picker %s\n", good ? "ok" : "FAILED");
  return good ? 0 : 1;
}
