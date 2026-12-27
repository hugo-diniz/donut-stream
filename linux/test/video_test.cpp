// The cutscene player on a two second red film with a tone (made by run.py).
#include <SDL.h>

#include <chrono>
#include <cstdio>

#include "video.h"

int main(int, char** argv) {
  SDL_Init(0);
  arc::VideoPlayer player;
  std::string err;
  if (!player.Open(argv[1], &err)) return printf("video FAILED: %s\n", err.c_str()), 1;
  const auto start = std::chrono::steady_clock::now();
  int pictures = 0;
  unsigned red = 0;
  for (bool fresh = false; player.Update(&fresh); SDL_Delay(5))
    if (fresh && ++pictures == 20) red = player.frame()[(player.height() / 2 * player.width() + player.width() / 2) * 4 + 2];
  const double took = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
  printf("%d pictures in %.2f s, sound %.2f s, red %u\n", pictures, took, player.duration(), red);
  arc::VideoPlayer other;
  const bool good = pictures >= 55 && took > 1.8 && took < 3.0 && red > 200 && !other.Open("/no/such/file", &err);
  printf("video %s\n", good ? "ok" : "FAILED");
  return good ? 0 : 1;
}
