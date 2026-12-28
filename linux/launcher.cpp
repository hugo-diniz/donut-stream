// The window before the game: the servers, how each one is doing, and what can be changed about them (Donut Stream).
//
// It only draws and asks. play.py starts it, keeps the profiles and does the checking; they talk in lines of fields
// with tabs between them.
//   in    clear | show 0/1 | server ID NAME ABOUT ADDRESS EDITABLE PLAYABLE NOTE | select ID | state ID ok/bad/wait/local |
//         error TEXT | progress PERCENT TEXT (from then on the window only shows how far an update is)
//   out   play ID | save ID NAME ADDRESS (no ID: a new one) | delete ID | probe ID | show 0/1
// Closing the window ends it without "play".
//
// LAUNCHER_SCRIPT="wait=300;click=100x200;text=abc;key=Tab;shot=a.png;quit" drives it in the tests.
#include <SDL.h>
#include <cairo.h>
#include <poll.h>
#include <unistd.h>

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <string>
#include <vector>

namespace {

constexpr int kW = 1040, kH = 600, kSide = 300, kColumn = 430;  // right of the column, only the picture

struct Server {
  std::string id, name, about, address, note, state = "wait";
  bool editable = false, playable = true;
};
struct Color {
  double r, g, b, a = 1;
};
constexpr Color kPanel{.02, .035, .12, .62}, kCard{1, 1, 1, .13}, kLine{1, 1, 1, .24}, kText{.97, .98, 1},
    kDim{.74, .79, .92}, kYellow{1, .81, .13}, kGreen{.36, .90, .52}, kRed{1, .52, .47},
    kInk{.10, .09, .04};

bool french = false;
const char* Say(const char* en, const char* fr) { return french ? fr : en; }

std::vector<Server> servers;
int chosen = -1;
bool adding = false, show_again = true, running = true, played = false, deleting = false;
std::string error, step;
int percent = -1;  // of an update; -1: the servers are shown

struct Field {
  std::string text;
  size_t caret = 0;
};
Field fields[2];  // name, address
int focus = -1;
double mouse_x = -1, mouse_y = -1;

struct Hot {
  double x, y, w, h;
  std::function<void()> act;
};
std::vector<Hot> hots;

void Send(const std::string& line) {
  printf("%s\n", line.c_str());
  fflush(stdout);
}
std::string Clean(std::string s) {
  for (char& c : s)
    if (c == '\t' || c == '\n' || c == '\r') c = ' ';
  const size_t a = s.find_first_not_of(' '), b = s.find_last_not_of(' ');
  return a == std::string::npos ? "" : s.substr(a, b - a + 1);
}
void Put(int i, const std::string& s) { fields[i].text = s, fields[i].caret = s.size(); }

void Choose(int i) {
  chosen = i, adding = false, focus = -1, deleting = false;
  error.clear();
  if (i >= 0) Put(0, servers[i].name), Put(1, servers[i].address);
}
void Add() {
  adding = true, deleting = false, focus = 0;
  error.clear();
  Put(0, ""), Put(1, "http://");
}
bool Editing() { return adding || (chosen >= 0 && servers[chosen].editable); }
bool Changed() {
  return adding || (chosen >= 0 && (Clean(fields[0].text) != servers[chosen].name ||
                                    Clean(fields[1].text) != servers[chosen].address));
}
void Save() {
  error.clear();
  Send("save\t" + (adding ? std::string() : servers[chosen].id) + "\t" + Clean(fields[0].text) + "\t" +
       Clean(fields[1].text));
}
void Play() {
  if (adding || chosen < 0 || !servers[chosen].playable || Changed()) return;
  Send("play\t" + servers[chosen].id);
  played = true, running = false;
}

// --- what play.py says -----------------------------------------------------------------------------------------------

void Hear(const std::string& line) {
  std::vector<std::string> f;
  for (size_t at = 0;;) {
    const size_t tab = line.find('\t', at);
    f.push_back(line.substr(at, tab == std::string::npos ? tab : tab - at));
    if (tab == std::string::npos) break;
    at = tab + 1;
  }
  f.resize(std::max<size_t>(f.size(), 8));
  auto find = [&](const std::string& id) {
    for (size_t i = 0; i < servers.size(); ++i)
      if (servers[i].id == id) return static_cast<int>(i);
    return -1;
  };
  if (f[0] == "clear") {
    servers.clear();
    Choose(-1);
  } else if (f[0] == "show") {
    show_again = f[1] == "1";
  } else if (f[0] == "server") {
    Server s;
    s.id = f[1], s.name = f[2], s.about = f[3], s.address = f[4], s.editable = f[5] == "1", s.playable = f[6] == "1";
    s.note = f[7];
    servers.push_back(s);
  } else if (f[0] == "select") {
    Choose(find(f[1]));
  } else if (f[0] == "state") {
    if (const int i = find(f[1]); i >= 0) servers[i].state = f[2];
  } else if (f[0] == "error") {
    error = f[1];
  } else if (f[0] == "progress") {
    percent = std::clamp(atoi(f[1].c_str()), 0, 100), step = f[2];
  }
}
// False when play.py is gone.
bool Listen() {
  static std::string kept;
  for (pollfd p{0, POLLIN, 0}; poll(&p, 1, 0) > 0;) {
    char buf[4096];
    const ssize_t n = read(0, buf, sizeof buf);
    if (n <= 0) return false;
    kept.append(buf, static_cast<size_t>(n));
    for (size_t end; (end = kept.find('\n')) != std::string::npos; kept.erase(0, end + 1)) Hear(kept.substr(0, end));
  }
  return true;
}

// --- drawing ---------------------------------------------------------------------------------------------------------

cairo_t* cr;
cairo_surface_t* backdrop = nullptr;

void Ink(Color c) { cairo_set_source_rgba(cr, c.r, c.g, c.b, c.a); }
void Round(double x, double y, double w, double h, double r) {
  cairo_new_sub_path(cr);
  cairo_arc(cr, x + w - r, y + r, r, -M_PI / 2, 0);
  cairo_arc(cr, x + w - r, y + h - r, r, 0, M_PI / 2);
  cairo_arc(cr, x + r, y + h - r, r, M_PI / 2, M_PI);
  cairo_arc(cr, x + r, y + r, r, M_PI, 3 * M_PI / 2);
  cairo_close_path(cr);
}
void Box(double x, double y, double w, double h, double r, Color c) { Round(x, y, w, h, r), Ink(c), cairo_fill(cr); }
void Frame(double x, double y, double w, double h, double r, Color c, double t = 1) {
  Round(x + t / 2, y + t / 2, w - t, h - t, r), Ink(c), cairo_set_line_width(cr, t), cairo_stroke(cr);
}
void Font(double size, bool bold) {
  cairo_select_font_face(cr, "sans-serif", CAIRO_FONT_SLANT_NORMAL,
                         bold ? CAIRO_FONT_WEIGHT_BOLD : CAIRO_FONT_WEIGHT_NORMAL);
  cairo_set_font_size(cr, size);
}
double Width(const std::string& s) {
  cairo_text_extents_t e;
  cairo_text_extents(cr, s.c_str(), &e);
  return e.x_advance;
}
size_t Back(const std::string& s, size_t at) {  // one character to the left, in UTF-8
  if (at) --at;
  while (at && (s[at] & 0xC0) == 0x80) --at;
  return at;
}
size_t Forth(const std::string& s, size_t at) {
  if (at < s.size()) ++at;
  while (at < s.size() && (s[at] & 0xC0) == 0x80) ++at;
  return at;
}
void Text(double x, double y, std::string s, double size, Color c, bool bold = false, double room = 0) {
  Font(size, bold);
  if (room > 0 && Width(s) > room) {
    while (!s.empty() && Width(s + "…") > room) s.erase(Back(s, s.size()));
    s += "…";
  }
  Ink(c), cairo_move_to(cr, x, y), cairo_show_text(cr, s.c_str());
}
// Words over several lines; returns the y after the last.
double Lines(double x, double y, const std::string& s, double size, Color c, double room) {
  Font(size, false);
  std::string line;
  for (size_t at = 0; at < s.size();) {
    size_t end = s.find(' ', at);
    if (end == std::string::npos) end = s.size();
    const std::string word = s.substr(at, end - at), longer = line.empty() ? word : line + " " + word;
    if (!line.empty() && Width(longer) > room) {
      Text(x, y, line, size, c), y += size * 1.45;
      line = word;
    } else {
      line = longer;
    }
    at = end + 1;
  }
  if (!line.empty()) Text(x, y, line, size, c), y += size * 1.45;
  return y;
}
bool Over(double x, double y, double w, double h) {
  return mouse_x >= x && mouse_x < x + w && mouse_y >= y && mouse_y < y + h;
}
double Button(double x, double y, double w, const char* label, bool on, bool main, std::function<void()> act) {
  const bool over = on && Over(x, y, w, 40);
  if (main)
    Box(x, y, w, 40, 9, on ? (over ? Color{1, .89, .42} : kYellow) : Color{1, 1, 1, .12});
  else
    Box(x, y, w, 40, 9, over ? kLine : kCard);
  Font(14.5, main);
  Text(x + (w - Width(label)) / 2, y + 25.5, label, 14.5, main ? (on ? kInk : kDim) : (on ? kText : kDim), main);
  if (on) hots.push_back({x, y, w, 40, std::move(act)});
  return x + w;
}
Color StateColor(const Server& s) {
  return s.state == "ok" || s.state == "local" ? kGreen : s.state == "bad" ? kRed : kDim;
}
const char* StateText(const Server& s) {
  if (s.state == "ok") return Say("Online", "En ligne");
  if (s.state == "local") return Say("Starts with the game", "Démarre avec le jeu");
  if (s.state == "bad") return Say("Does not answer", "Ne répond pas");
  return Say("Checking...", "Vérification...");
}

void DrawField(int i, double x, double y, double w, const char* label) {
  Text(x, y, label, 12.5, kDim);
  y += 9;
  const bool on = Editing(), in = on && focus == i;
  if (on) Box(x, y, w, 38, 8, kCard);
  Frame(x, y, w, 38, 8, in ? kYellow : kLine, in ? 1.6 : 1);
  Field& f = fields[i];
  Font(14.5, false);
  cairo_save(cr);
  cairo_rectangle(cr, x + 10, y, w - 20, 38), cairo_clip(cr);
  const double caret = Width(f.text.substr(0, f.caret)), shift = std::max(0.0, caret - (w - 24));
  Text(x + 12 - shift, y + 24.5, f.text, 14.5, on ? kText : kDim);
  if (in && SDL_GetTicks() / 530 % 2 == 0) {
    Ink(kYellow), cairo_rectangle(cr, x + 12 - shift + caret, y + 10, 1.5, 19), cairo_fill(cr);
  }
  cairo_restore(cr);
  if (on) hots.push_back({x, y, w, 38, [i] { focus = i, fields[i].caret = fields[i].text.size(); }});
}

void Draw() {
  hots.clear();
  if (backdrop) {  // the player's own picture, over the whole window
    const double pw = cairo_image_surface_get_width(backdrop), ph = cairo_image_surface_get_height(backdrop);
    const double scale = std::max(kW / pw, kH / ph);
    cairo_save(cr);
    cairo_translate(cr, (kW - pw * scale) / 2, (kH - ph * scale) / 2), cairo_scale(cr, scale, scale);
    cairo_set_source_surface(cr, backdrop, 0, 0), cairo_paint(cr);
    cairo_restore(cr);
  } else {
    cairo_pattern_t* sky = cairo_pattern_create_linear(0, 0, kW, kH);
    cairo_pattern_add_color_stop_rgb(sky, 0, .06, .30, .72), cairo_pattern_add_color_stop_rgb(sky, 1, .02, .06, .30);
    cairo_set_source(cr, sky), cairo_paint(cr), cairo_pattern_destroy(sky);
  }
  Box(0, 0, kSide, kH, 0.01, kPanel);
  Box(kSide + 16, 16, kColumn + 40, kH - 32, 14, {.02, .035, .12, .42});
  // A donut, drawn here: nothing of the game's is in this window.
  cairo_set_line_width(cr, 11);
  Ink({.82, .60, .33}), cairo_arc(cr, 43, 44, 13, 0, 2 * M_PI), cairo_stroke(cr);
  cairo_set_line_width(cr, 7.5);
  Ink({.98, .56, .72}), cairo_arc(cr, 43, 43, 13, 0, 2 * M_PI), cairo_stroke(cr);
  for (int i = 0; i < 7; ++i) {
    const double a = i * 0.9 + 0.3;
    Ink(i % 3 == 0 ? kYellow : i % 3 == 1 ? Color{.55, .85, 1} : kText);
    cairo_arc(cr, 43 + 13 * std::cos(a), 43 + 13 * std::sin(a), 1.3, 0, 2 * M_PI), cairo_fill(cr);
  }
  Text(76, 50, "Donut Stream", 20, kText, true);
  if (percent >= 0) {  // an update is going on: only how far it is
    const double x = kSide + 44, w = kColumn - 16;
    Text(24, 98, Say("UPDATE", "MISE À JOUR"), 11.5, kYellow, true);
    Lines(24, 128, Say("Your town and your settings are kept.", "Ta ville et tes réglages sont gardés."), 13, kDim,
          kSide - 48);
    Text(x, 220, Say("Updating Donut Stream", "Mise à jour de Donut Stream"), 22, kText, true);
    Text(x, 262, step, 14.5, kDim, false, w);
    Box(x, 284, w, 14, 7, kCard);
    if (percent > 0) Box(x, 284, std::max(14.0, w * percent / 100), 14, 7, kYellow);
    Text(x, 326, std::to_string(percent) + " %", 14.5, kText, true);
    Lines(x, 364, Say("This takes a few minutes, longer when the game's code has to be converted again. The game starts "
                      "by itself afterwards. Closing this window does not stop it.",
                      "Compte quelques minutes, un peu plus si le code du jeu doit être reconverti. Le jeu démarre tout "
                      "seul ensuite. Fermer cette fenêtre n'arrête rien."), 13, kDim, w);
    return;
  }
  Text(24, 98, Say("SERVERS", "SERVEURS"), 11.5, kYellow, true);

  double y = 110;
  const int fit = 5, first = std::clamp(chosen - fit + 1, 0, std::max(0, static_cast<int>(servers.size()) - fit));
  for (int i = first; i < static_cast<int>(servers.size()) && i < first + fit; ++i, y += 66) {
    const Server& s = servers[i];
    const bool mine = i == chosen && !adding;
    if (mine || Over(16, y, kSide - 32, 58)) Box(16, y, kSide - 32, 58, 10, mine ? kCard : Color{1, 1, 1, .06});
    if (mine) Box(16, y + 13, 3.5, 32, 1.7, kYellow);
    Ink(StateColor(s)), cairo_arc(cr, 38, y + 23, 4.5, 0, 2 * M_PI), cairo_fill(cr);
    Text(54, y + 28, s.name, 14.5, s.playable ? kText : kDim, mine, kSide - 86);
    Text(54, y + 46, s.playable ? StateText(s) : Say("Needs another APK", "Demande un autre APK"), 12, kDim);
    hots.push_back({16, y, kSide - 32, 58, [i] { Choose(i); }});
  }
  Button(16, kH - 58, kSide - 32, Say("Add a server", "Ajouter un serveur"), !adding, false, Add);

  const double x = kSide + 36, w = kColumn;
  if (adding || chosen >= 0) {
    const Server* s = adding ? nullptr : &servers[chosen];
    Text(x, 60, s ? s->name : Say("New server", "Nouveau serveur"), 23, kText, true, w);
    double at = Lines(x, 88, s ? s->about : Say("A Tapped Out server that already runs, at home for instance.",
                                                 "Un serveur Tapped Out qui tourne déjà, chez toi par exemple."),
                      13.5, kDim, w);
    if (s) {
      Ink(StateColor(*s)), cairo_arc(cr, x + 5, at + 8, 4.5, 0, 2 * M_PI), cairo_fill(cr);
      Text(x + 18, at + 13, StateText(*s), 13.5, kText);
      const char* again = Say("Check again", "Vérifier");
      if (s->state != "local" && s->state != "wait") {
        Font(13.5, false);
        const double from = x + 34 + Width(StateText(*s)), wide = Width(again);
        Text(from, at + 13, again, 13.5, Over(from, at, wide, 18) ? kText : kYellow);
        hots.push_back({from, at - 4, wide, 24, [] {
                          servers[chosen].state = "wait";
                          Send("probe\t" + servers[chosen].id);
                        }});
      }
    }
    DrawField(0, x, 176, w, Say("Name", "Nom"));
    DrawField(1, x, 250, w, Say("Address", "Adresse"));
    double low = 324;
    if (!error.empty()) low = Lines(x, low, error, 13.5, kRed, w);
    if (s && !s->playable) low = Lines(x, low, s->note, 13.5, kYellow, w);
    if (Editing()) {
      double from = Button(x, 372, 130, Say("Save", "Enregistrer"), Changed(), false, Save) + 10;
      if (Changed())
        Button(from, 372, 110, Say("Cancel", "Annuler"), true, false, [] { Choose(chosen); });
      else
        Button(from, 372, deleting ? 190 : 120,
               deleting ? Say("Really remove it?", "Vraiment supprimer ?") : Say("Remove", "Supprimer"), true, false, [] {
                 if (deleting) Send("delete\t" + servers[chosen].id);
                 deleting = !deleting;
               });
    } else if (error.empty() && s->playable) {
      Lines(x, low, Say("These settings belong to this server and cannot be changed.",
                        "Ces réglages sont ceux de ce serveur, ils ne se modifient pas."), 13, kDim, w);
    }
  }
  Ink(kLine), cairo_rectangle(cr, x, kH - 88, w, 1), cairo_fill(cr);
  Frame(x, kH - 60, 18, 18, 4, show_again ? kYellow : kDim, 1.5);
  if (show_again) {
    Ink(kYellow), cairo_set_line_width(cr, 2.2), cairo_move_to(cr, x + 4.5, kH - 51.5);
    cairo_line_to(cr, x + 8, kH - 47.5), cairo_line_to(cr, x + 14, kH - 55.5), cairo_stroke(cr);
  }
  Text(x + 28, kH - 46, Say("Show at every start", "Afficher à chaque lancement"), 13.5, kText);
  hots.push_back({x, kH - 66.0, 230, 30, [] { show_again = !show_again, Send(show_again ? "show\t1" : "show\t0"); }});
  Button(x + w - 150, kH - 71, 150, Say("Play", "Jouer"),
         !adding && chosen >= 0 && servers[chosen].playable && !Changed(), true, Play);
}

// --- keys and mouse --------------------------------------------------------------------------------------------------

void Type(const std::string& s) {
  if (focus < 0 || !Editing()) return;
  Field& f = fields[focus];
  if (f.text.size() + s.size() > 200) return;
  f.text.insert(f.caret, s), f.caret += s.size();
}
void Key(SDL_Keycode k, bool ctrl) {
  if (percent >= 0) return;
  if (k == SDLK_ESCAPE) {
    if (Editing() && Changed()) Choose(chosen);
    else running = false;
  } else if (k == SDLK_RETURN || k == SDLK_KP_ENTER) {
    if (Editing() && Changed()) Save();
    else Play();
  } else if (focus < 0 && (k == SDLK_UP || k == SDLK_DOWN) && !servers.empty()) {
    Choose(std::clamp(chosen + (k == SDLK_UP ? -1 : 1), 0, static_cast<int>(servers.size()) - 1));
  } else if (Editing()) {
    if (k == SDLK_TAB) {
      focus = focus == 0 ? 1 : 0;
      return;
    }
    if (focus < 0) return;
    Field& f = fields[focus];
    if (k == SDLK_BACKSPACE && f.caret) {
      const size_t from = ctrl ? 0 : Back(f.text, f.caret);
      f.text.erase(from, f.caret - from), f.caret = from;
    } else if (k == SDLK_DELETE) {
      f.text.erase(f.caret, Forth(f.text, f.caret) - f.caret);
    } else if (k == SDLK_LEFT) {
      f.caret = Back(f.text, f.caret);
    } else if (k == SDLK_RIGHT) {
      f.caret = Forth(f.text, f.caret);
    } else if (k == SDLK_HOME) {
      f.caret = 0;
    } else if (k == SDLK_END) {
      f.caret = f.text.size();
    } else if (ctrl && k == SDLK_v) {
      if (char* clip = SDL_GetClipboardText()) Type(Clean(clip)), SDL_free(clip);
    }
  }
}
void Click(double x, double y) {
  if (percent >= 0) return;
  for (size_t i = hots.size(); i-- > 0;)
    if (const Hot h = hots[i]; x >= h.x && x < h.x + h.w && y >= h.y && y < h.y + h.h) return h.act();
  focus = -1, deleting = false;
}

}  // namespace

int main(int argc, char** argv) {
  french = argc > 1 && strcmp(argv[1], "fr") == 0;
  if (SDL_Init(SDL_INIT_VIDEO) != 0) return fprintf(stderr, "launcher: %s\n", SDL_GetError()), 3;
  SDL_Window* window = SDL_CreateWindow("Donut Stream", SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED, kW, kH,
                                        SDL_WINDOW_ALLOW_HIGHDPI);
  if (!window) return fprintf(stderr, "launcher: %s\n", SDL_GetError()), 3;
  if (SDL_Surface* icon = argc > 2 ? SDL_LoadBMP(argv[2]) : nullptr) SDL_SetWindowIcon(window, icon), SDL_FreeSurface(icon);
  if (argc > 3) {
    backdrop = cairo_image_surface_create_from_png(argv[3]);
    if (cairo_surface_status(backdrop) != CAIRO_STATUS_SUCCESS) cairo_surface_destroy(backdrop), backdrop = nullptr;
  }
  SDL_StartTextInput();
  std::string script = getenv("LAUNCHER_SCRIPT") ? getenv("LAUNCHER_SCRIPT") : "";
  Uint32 next = 0;
  while (running) {
    if (!Listen()) break;
    SDL_Event e;
    if (SDL_WaitEventTimeout(&e, 40)) do {
        if (e.type == SDL_QUIT) running = false;
        else if (e.type == SDL_MOUSEMOTION) mouse_x = e.motion.x, mouse_y = e.motion.y;
        else if (e.type == SDL_WINDOWEVENT && e.window.event == SDL_WINDOWEVENT_LEAVE) mouse_x = mouse_y = -1;
        else if (e.type == SDL_MOUSEBUTTONDOWN && e.button.button == SDL_BUTTON_LEFT) Click(e.button.x, e.button.y);
        else if (e.type == SDL_TEXTINPUT) Type(e.text.text);
        else if (e.type == SDL_KEYDOWN) Key(e.key.keysym.sym, (e.key.keysym.mod & KMOD_CTRL) != 0);
      } while (running && SDL_PollEvent(&e));
    SDL_Surface* to = SDL_GetWindowSurface(window);
    if (!to) return fprintf(stderr, "launcher: %s\n", SDL_GetError()), 3;
    cairo_surface_t* image = cairo_image_surface_create(CAIRO_FORMAT_RGB24, to->w, to->h);
    cr = cairo_create(image);
    cairo_scale(cr, to->w / static_cast<double>(kW), to->h / static_cast<double>(kH));
    Draw();
    cairo_destroy(cr), cairo_surface_flush(image);
    SDL_ConvertPixels(to->w, to->h, SDL_PIXELFORMAT_RGB888, cairo_image_surface_get_data(image),
                      cairo_image_surface_get_stride(image), to->format->format, to->pixels, to->pitch);
    SDL_UpdateWindowSurface(window);
    if (!script.empty() && SDL_GetTicks() >= next) {
      const size_t end = std::min(script.find(';'), script.size());
      const std::string step = script.substr(0, end), value = step.substr(std::min(step.find('=') + 1, step.size()));
      script.erase(0, end + 1);
      double x = 0, y = 0;
      if (step.rfind("wait=", 0) == 0) next = SDL_GetTicks() + static_cast<Uint32>(atoi(value.c_str()));
      else if (step.rfind("click=", 0) == 0 && sscanf(value.c_str(), "%lfx%lf", &x, &y) == 2) Click(x, y);
      else if (step.rfind("text=", 0) == 0) Type(value);
      else if (step.rfind("key=", 0) == 0) Key(SDL_GetKeyFromName(value.c_str()), false);
      else if (step.rfind("shot=", 0) == 0) cairo_surface_write_to_png(image, value.c_str());
      else if (step == "quit") running = false;
    }
    cairo_surface_destroy(image);
  }
  SDL_Quit();
  return played ? 0 : 1;
}
