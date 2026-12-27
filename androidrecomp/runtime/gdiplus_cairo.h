// gdiplus_cairo.h -- the few GDI+ classes settings_panel.cpp draws its card with, on cairo (Donut Stream).
//
// The F1 panel's layout, texts and hit tests are the Windows code, unchanged; only what paints is different. Not a
// general GDI+: exactly the calls the panel makes. Text sits where GDI+ puts Segoe UI, whatever the desktop's sans
// font is: the first baseline 1.079 em under the top, lines 1.33 em apart, a sixth of an em free on either side.
#pragma once
#if !defined(_WIN32)
#include <cairo.h>
#include <strings.h>

#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>

#define _stricmp strcasecmp
#define APIENTRY
using BYTE = unsigned char;
using ULONG_PTR = uintptr_t;
constexpr int PixelFormat32bppPARGB = 0;
constexpr unsigned MOVEFILE_REPLACE_EXISTING = 1, MOVEFILE_WRITE_THROUGH = 8;
inline int MoveFileExA(const char* from, const char* to, unsigned) { return rename(from, to) == 0; }

namespace Gdiplus {

enum { FontStyleRegular, FontStyleBold };
enum { UnitPixel };
enum { SmoothingModeAntiAlias };
enum { TextRenderingHintAntiAliasGridFit };
enum { PixelOffsetModeHalf };
enum { ImageLockModeRead };
enum Status { Ok, GenericError };
enum StringAlignment { StringAlignmentNear, StringAlignmentCenter, StringAlignmentFar };

struct GdiplusStartupInput {};
inline Status GdiplusStartup(ULONG_PTR* token, const GdiplusStartupInput*, void*) { return *token = 1, Ok; }

struct PointF {
  float X, Y;
  PointF(float x = 0, float y = 0) : X(x), Y(y) {}
};
struct RectF {
  float X, Y, Width, Height;
  RectF(float x = 0, float y = 0, float w = 0, float h = 0) : X(x), Y(y), Width(w), Height(h) {}
};
struct Rect {
  int X, Y, Width, Height;
  Rect(int x, int y, int w, int h) : X(x), Y(y), Width(w), Height(h) {}
};

class Color {
 public:
  Color(BYTE a, BYTE r, BYTE g, BYTE b) : a_(a), r_(r), g_(g), b_(b) {}
  BYTE GetA() const { return a_; }
  BYTE GetR() const { return r_; }
  BYTE GetG() const { return g_; }
  BYTE GetB() const { return b_; }
  void Use(cairo_t* c) const { cairo_set_source_rgba(c, r_ / 255., g_ / 255., b_ / 255., a_ / 255.); }

 private:
  BYTE a_, r_, g_, b_;
};
struct SolidBrush {
  Color color;
  explicit SolidBrush(const Color& c) : color(c) {}
};
struct Pen {
  Color color;
  float width;
  Pen(const Color& c, float w) : color(c), width(w) {}
};

struct FontFamily {
  bool semibold;
  explicit FontFamily(const wchar_t* name) : semibold(std::wstring(name).find(L"Semibold") != std::wstring::npos) {}
};
struct Font {
  float size;
  bool bold;
  Font(const FontFamily* f, float s, int style, int) : size(s), bold(style == FontStyleBold || f->semibold) {}
};
struct StringFormat {
  StringAlignment across = StringAlignmentNear, down = StringAlignmentNear;
  void SetAlignment(StringAlignment a) { across = a; }
  void SetLineAlignment(StringAlignment a) { down = a; }
};

// Arcs in degrees, clockwise from three o'clock, joined by lines, as GDI+ has them.
class GraphicsPath {
 public:
  void AddArc(float x, float y, float w, float h, float start, float sweep) { arcs_.push_back({x, y, w, h, start, sweep}); }
  void CloseFigure() {}
  void Trace(cairo_t* c) const {
    constexpr double kDegree = 3.14159265358979323846 / 180;
    cairo_new_path(c);
    for (const Arc& a : arcs_)
      cairo_arc(c, a.x + a.w / 2, a.y + a.h / 2, a.w / 2, a.start * kDegree, (a.start + a.sweep) * kDegree);
    cairo_close_path(c);
  }

 private:
  struct Arc {
    float x, y, w, h, start, sweep;
  };
  std::vector<Arc> arcs_;
};
struct Region {
  RectF rect;
  explicit Region(const RectF& r) : rect(r) {}
};

struct BitmapData {
  void* Scan0;
  int Stride;
};
class Bitmap {
 public:
  Bitmap(int w, int h, int) : surface_(cairo_image_surface_create(CAIRO_FORMAT_ARGB32, w, h)) {}
  ~Bitmap() { cairo_surface_destroy(surface_); }
  Bitmap(const Bitmap&) = delete;
  Bitmap& operator=(const Bitmap&) = delete;
  Status LockBits(const Rect*, int, int, BitmapData* d) {
    cairo_surface_flush(surface_);
    d->Scan0 = cairo_image_surface_get_data(surface_);
    d->Stride = cairo_image_surface_get_stride(surface_);
    return d->Scan0 ? Ok : GenericError;
  }
  void UnlockBits(BitmapData*) {}
  cairo_surface_t* surface() const { return surface_; }

 private:
  cairo_surface_t* surface_;
};

class Graphics {
 public:
  explicit Graphics(Bitmap* b) : c_(cairo_create(b->surface())) {}
  ~Graphics() { cairo_destroy(c_); }
  Graphics(const Graphics&) = delete;
  Graphics& operator=(const Graphics&) = delete;

  void Clear(const Color& color) {
    cairo_save(c_);
    cairo_set_operator(c_, CAIRO_OPERATOR_SOURCE);
    color.Use(c_);
    cairo_paint(c_);
    cairo_restore(c_);
  }
  void SetSmoothingMode(int) {}
  void SetTextRenderingHint(int) {}
  void SetPixelOffsetMode(int) {}
  void ScaleTransform(float x, float y) { cairo_scale(c_, x, y); }
  void TranslateTransform(float x, float y) { cairo_translate(c_, x, y); }
  void SetClip(const Region* r) {
    cairo_new_path(c_);
    cairo_rectangle(c_, r->rect.X, r->rect.Y, r->rect.Width, r->rect.Height);
    cairo_clip(c_);
  }
  void ResetClip() { cairo_reset_clip(c_); }

  void FillPath(const SolidBrush* b, const GraphicsPath* p) { p->Trace(c_), Fill(b); }
  void FillRectangle(const SolidBrush* b, float x, float y, float w, float h) {
    cairo_new_path(c_);
    cairo_rectangle(c_, x, y, w, h);
    Fill(b);
  }
  void FillEllipse(const SolidBrush* b, float x, float y, float w, float h) {
    cairo_new_path(c_);
    cairo_arc(c_, x + w / 2, y + h / 2, w / 2, 0, 6.283185307179586);
    Fill(b);
  }
  void FillPolygon(const SolidBrush* b, const PointF* p, int n) {
    cairo_new_path(c_);
    for (int i = 0; i < n; ++i) cairo_line_to(c_, p[i].X, p[i].Y);
    cairo_close_path(c_);
    Fill(b);
  }
  void DrawPath(const Pen* pen, const GraphicsPath* p) { p->Trace(c_), Stroke(pen); }
  void DrawLine(const Pen* pen, float x0, float y0, float x1, float y1) {
    cairo_new_path(c_);
    cairo_move_to(c_, x0, y0);
    cairo_line_to(c_, x1, y1);
    Stroke(pen);
  }

  void DrawString(const wchar_t* s, int, const Font* f, const PointF& at, const SolidBrush* b) {
    DrawString(s, -1, f, RectF(at.X, at.Y, 0, 0), nullptr, b);
  }
  // A rectangle without a width is a point: nothing wraps.
  void DrawString(const wchar_t* s, int, const Font* f, const RectF& in, const StringFormat* format, const SolidBrush* b) {
    Use(f);
    b->color.Use(c_);
    const std::vector<std::string> lines = Wrap(s, f, in.Width);
    const float pad = f->size / 6, step = 1.33f * f->size;
    float y = in.Y;
    if (format && format->down == StringAlignmentCenter) y += (in.Height - step * lines.size()) / 2;
    for (const std::string& line : lines) {
      float x = in.X + pad;
      if (format && format->across == StringAlignmentFar) x = in.X + in.Width - pad - Width(line);
      if (format && format->across == StringAlignmentCenter) x = in.X + (in.Width - Width(line)) / 2;
      cairo_move_to(c_, x, y + 1.079f * f->size);
      cairo_show_text(c_, line.c_str());
      y += step;
    }
    cairo_new_path(c_);
  }
  void MeasureString(const wchar_t* s, int, const Font* f, const PointF&, RectF* out) {
    MeasureString(s, -1, f, RectF(), out);
  }
  void MeasureString(const wchar_t* s, int, const Font* f, const RectF& in, RectF* out) {
    Use(f);
    float widest = 0;
    const std::vector<std::string> lines = Wrap(s, f, in.Width);
    for (const std::string& line : lines) widest = std::max(widest, Width(line));
    *out = RectF(in.X, in.Y, widest + f->size / 3, 1.33f * f->size * lines.size());
  }

 private:
  void Fill(const SolidBrush* b) { b->color.Use(c_), cairo_fill(c_); }
  void Stroke(const Pen* pen) {
    pen->color.Use(c_);
    cairo_set_line_width(c_, pen->width);
    cairo_stroke(c_);
  }
  void Use(const Font* f) {
    cairo_select_font_face(c_, "sans-serif", CAIRO_FONT_SLANT_NORMAL,
                           f->bold ? CAIRO_FONT_WEIGHT_BOLD : CAIRO_FONT_WEIGHT_NORMAL);
    cairo_set_font_size(c_, f->size);
  }
  float Width(const std::string& line) {
    cairo_text_extents_t e;
    cairo_text_extents(c_, line.c_str(), &e);
    return static_cast<float>(e.x_advance);
  }
  std::vector<std::string> Wrap(const wchar_t* s, const Font* f, float width) {
    std::string text;
    for (; *s; ++s) {
      const unsigned u = static_cast<unsigned>(*s);
      if (u < 0x80) text += static_cast<char>(u);
      else if (u < 0x800) text += {static_cast<char>(0xC0 | u >> 6), static_cast<char>(0x80 | (u & 63))};
      else text += {static_cast<char>(0xE0 | u >> 12), static_cast<char>(0x80 | (u >> 6 & 63)), static_cast<char>(0x80 | (u & 63))};
    }
    std::vector<std::string> lines(1);
    if (width <= 0) return lines[0] = text, lines;
    const float room = width - f->size / 3;
    for (size_t at = 0; at < text.size();) {
      size_t end = text.find(' ', at);
      if (end == std::string::npos) end = text.size();
      const std::string word = text.substr(at, end - at);
      std::string& line = lines.back();
      if (line.empty()) line = word;
      else if (Width(line + " " + word) <= room) line += " " + word;
      else lines.push_back(word);
      at = end + 1;
    }
    return lines;
  }

  cairo_t* c_;
};

}  // namespace Gdiplus
#endif
