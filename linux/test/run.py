#!/usr/bin/env python3
"""run.py [WORK] -- tests the Linux build without any game file (about half a minute after the first build).

guest.c, a small arm64 Android library that uses what the game uses, is compiled, converted by lifter.py, built with
linux/build.py and run by arc_boot in a virtual screen. Run it in the build container:

    podman build -t donut-stream-build linux
    podman run --rm --security-opt label=disable -v "$PWD":/src donut-stream-build python3 /src/linux/test/run.py

WORK (default out/linux-test in the repository, which git ignores) keeps the compiled parts for the next run.
"""
import http.server
import os
import re
import subprocess
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.dirname(os.path.dirname(HERE))
WORK = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(SOURCE, "out", "linux-test"))
RUNTIME = os.path.join(SOURCE, "androidrecomp", "runtime")
BRIDGE = "Java_com_bight_android_jni_BGCoreJNIBridge_"
problems = []


def check(name, good):
    print("%-44s %s" % (name, "ok" if good else "FAILED"), flush=True)
    if not good:
        problems.append(name)


def tool(*command):
    r = subprocess.run(command, cwd=WORK, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    if r.returncode:
        sys.exit("%s\nFAILED: %s" % (r.stdout[-4000:], " ".join(command)))
    return r.stdout


class Probe(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"donut")

    def log_message(self, *_):
        pass


def boot(name, *args, **env):
    """Runs the library; returns the exit code and everything it said."""
    setting = {"ARC_ANY_LIBRARY": "1", "ARC_LEAK_FREE": "1", "ARC_QUARANTINE_MB": "64", "ARC_ZERO_HEAP": "1", "ALSOFT_DRIVERS": "null", "SDL_VIDEODRIVER": "x11", "SDL_AUDIODRIVER": "dummy",
               "ARC_SETTINGS_INI": os.path.join(WORK, "settings.ini"), **env}
    command = ["xvfb-run", "-a", "-s", "-screen 0 1600x900x24", os.path.join(WORK, "build", "arc_boot"), "--window",
               "--assets=" + os.path.join(WORK, "work"), *args, os.path.join(WORK, "libguest.so")]
    try:
        r = subprocess.run(command, cwd=WORK, env={**os.environ, **setting}, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=60)
        code, said = r.returncode, r.stdout
    except subprocess.TimeoutExpired as e:
        code, said = "no end after 60 s", e.stdout or b""
    said = said.decode("utf-8", "replace")
    with open(os.path.join(WORK, name + ".log"), "w", encoding="utf-8") as f:
        f.write(said)
    return code, said


def pixel(name, x, y):
    with open(os.path.join(WORK, name), "rb") as f:
        head = re.match(rb"P6\s(\d+) (\d+)\s255\s", f.read(64))
        width = int(head.group(1))
        f.seek(head.end() + 3 * (y * width + x))
        return tuple(f.read(3))


def main():
    os.makedirs(os.path.join(WORK, "work"), exist_ok=True)
    tool("aarch64-linux-gnu-gcc", "-O1", "-fPIC", "-shared", "-nostdlib", "-ffreestanding", "-fno-builtin", "-w",
         "-mno-outline-atomics", "-Wl,-soname,libguest.so", "-Wl,--hash-style=sysv", "-o", "libguest.so",
         os.path.join(HERE, "guest.c"))
    said = tool(sys.executable, os.path.join(SOURCE, "androidrecomp", "tools", "lifter.py"), "libguest.so", "--out",
                "generated", "--shards", "1")
    check("every instruction converted", "(100.00%)" in said)
    tool(sys.executable, os.path.join(SOURCE, "linux", "build.py"), "generated", "build")
    tool("ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "color=red:s=640x480:d=2:r=24", "-f", "lavfi", "-i",
         "sine=440:d=2", "-c:v", "mpeg4", "-c:a", "aac", "film.mp4")
    flags = subprocess.run(["pkg-config", "--cflags", "--libs", "sdl2"], capture_output=True, text=True).stdout.split()
    tool("clang++", "-std=c++17", "-w", "-I" + RUNTIME, os.path.join(HERE, "video_test.cpp"),
         os.path.join(RUNTIME, "video_ffmpeg.cpp"), os.path.join(RUNTIME, "host_posix.cpp"), "-pthread", "-o",
         "video_test", *flags)
    film = subprocess.Popen([os.path.join(WORK, "video_test"), "film.mp4"], cwd=WORK, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True, env={**os.environ, "SDL_AUDIODRIVER": "dummy"})

    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Probe)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    with open(os.path.join(WORK, "settings.ini"), "w") as f:
        f.write("# kept\nZoomLimits = vanilla\n")
    entries = ["--entry=" + e for e in ("Java_test_init", "Java_test_net", "Java_test_sound", BRIDGE + "OGLESRender")]
    code, said = boot("all", *entries, "--loop", "--frames=30", "--shot=" + os.path.join(WORK, "last.ppm"), GUEST_TEST_PORT=str(web.server_port),
                      ARC_WINDOW_SCRIPT="6:panel,8:panelrow=ZoomLimits:custom,10:shot=%s/panel.ppm,12:panel,"
                                        "14:shot=%s/town.ppm,16:size=1000x600" % (WORK, WORK))
    dice = re.findall(r"^guest: dice (\w+)", said, re.M)
    results = re.findall(r"^guest: (.*) (ok|FAILED)$", said, re.M)
    for name, result in results:
        check("game code: " + name, result == "ok")
    with open(os.path.join(HERE, "guest.c"), encoding="utf-8") as f:
        source = f.read()
    # Each "check(" in guest.c speaks once, but the function itself does not and the shaders' speaks twice.
    launcher = subprocess.run([sys.executable, os.path.join(HERE, "launcher_test.py")], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, timeout=120)
    check("launcher (backups, log to share, check)", launcher.returncode == 0)
    if launcher.returncode:
        print(launcher.stdout)
    check("no check was left out", len(results) == len(re.findall(r"\bcheck\(", source)))
    check("a thread's fault is reported", "faulted: Segmentation fault on write of 0x123" in said)
    check("reading unmapped memory is refused", "guarded memory reads: ok" in said)
    check("normal exit", code == 0)
    check("graphics calls on their own thread", "[glq] graphics calls on their own thread" in said)
    code, plain = boot("one-thread", "--entry=Java_test_init", "--entry=" + BRIDGE + "OGLESRender", "--loop", "--frames=20",
                       "--shot=" + os.path.join(WORK, "plain.ppm"), ARC_GL_THREAD="0")
    check("graphics calls on the game's thread", code == 0 and "[glq]" not in plain and
          pixel("plain.ppm", 640, 360) == (255, 217, 26))
    with open(os.path.join(WORK, "update.ini"), "w") as f:
        f.write("Latest = 1.10.0\n")
    code, _ = boot("update", "--entry=Java_test_init", "--entry=" + BRIDGE + "OGLESRender", "--loop", "--frames=400",
                   ARC_VERSION="1.9.3", ARC_UPDATE_FILE=os.path.join(WORK, "update.ini"),
                   ARC_UPDATE_REQUEST=os.path.join(WORK, "update-request"),
                   ARC_WINDOW_SCRIPT="4:panel,6:panelrow=AutoUpdate,8:shot=%s/updates.ppm,10:panelrow=UpdateNow" % WORK)
    asked = open(os.path.join(WORK, "update-request")).read() if os.path.exists(os.path.join(WORK, "update-request")) else ""
    check("F1 panel asks for the update and closes", code == 0 and asked == "update")
    check("picture: the triangle", pixel("town.ppm", 640, 360) == (255, 217, 26))
    check("picture: the background", pixel("town.ppm", 5, 5) == (51, 102, 204))
    check("F1 panel drawn", pixel("panel.ppm", 640, 360) != (255, 217, 26))
    with open(os.path.join(WORK, "settings.ini")) as f:
        saved = f.read()
    check("F1 panel saves", "# kept" in saved and "ZoomLimits = custom" in saved)
    check("window resized", open(os.path.join(WORK, "last.ppm"), "rb").read(12).startswith(b"P6\n1000 600"))

    code, said = boot("sharp", "--entry=Java_test_init", "--entry=" + BRIDGE + "OGLESRender", "--loop", "--frames=20",
                      "--shot=" + os.path.join(WORK, "sharp.ppm"), ARC_RENDER_SCALE="2", ARC_SHARPEN="1")
    _, auto = boot("auto", "--entry=Java_test_init", "--entry=" + BRIDGE + "OGLESRender", "--loop", "--frames=150",
                   ARC_RENDER_SCALE="auto")
    check("automatic resolution", "automatic resolution: starts with" in auto)
    check("sharpened picture: shader and size", "sharpening shader: ok" in said and "into a 2560x1440 target" in said)
    check("sharpened picture: colours kept", pixel("sharp.ppm", 640, 360) == (255, 217, 26) and
          {pixel("sharp.ppm", x, y) for x in (0, 1279) for y in (0, 719)} == {(51, 102, 204)})

    state = os.path.join(WORK, "window.ini")
    with open(state, "w") as f:
        f.write("fullscreen = 0\nmaximized = 0\nleft = 100\ntop = 80\nright = 1000\nbottom = 580\n")
    code, said = boot("fault", "--entry=Java_test_init", "--entry=" + BRIDGE + "OGLESRender", "--loop", "--frames=30", GUEST_TEST_FAULT="1",
                      ARC_WINDOW_STATE=state)
    check("other random numbers in every run", len(set(dice + re.findall(r"^guest: dice (\w+)", said, re.M))) == 2)
    check("a fault is reported", "access violation on write of 0x456" in said)
    check("a fault ends the game with exit code 2", code == 2)
    with open(state) as f:
        saved = f.read()
    check("window size kept between sessions", re.findall(r"= (\d+)", saved) == ["0", "0", "100", "80", "1000", "580"]
          and saved.startswith("# The game window"))

    bin_dir = os.path.join(WORK, "bin")
    os.makedirs(bin_dir, exist_ok=True)
    with open(os.path.join(bin_dir, "kdialog"), "w") as f:  # answers 3 when it is first asked, then cancels
        f.write('#!/bin/sh\n[ -e "$PICKED" ] && exit 1\ntouch "$PICKED"\necho 3\n')
    os.chmod(f.name, 0o755)
    picked = os.path.join(WORK, "picked")
    if os.path.exists(picked):
        os.remove(picked)
    parts = [os.path.join(WORK, "build", "obj", g, n) for g in ("runtime", "zlib", "game")
             for n in os.listdir(os.path.join(WORK, "build", "obj", g)) if n.endswith(".obj")]
    tool("clang++", "-std=c++17", "-w", "-DARC_HAVE_SDL2", "-I" + RUNTIME, os.path.join(HERE, "picker_test.cpp"), *parts,
         "-pthread", "-o", "picker_test", *flags, "-lopenal", "-lcairo", "-ldl")
    r = subprocess.run(["xvfb-run", "-a", os.path.join(WORK, "picker_test")], capture_output=True, text=True, timeout=60,
                       env={**os.environ, "PATH": bin_dir + ":" + os.environ["PATH"], "PICKED": picked,
                            "XDG_CURRENT_DESKTOP": "KDE", "SDL_VIDEODRIVER": "x11"})
    check("list dialog", "picker ok" in r.stdout)
    check("video", "video ok" in film.communicate(timeout=30)[0])
    print("\n%s (logs in %s)" % ("FAILED: " + ", ".join(problems) if problems else "all ok", WORK))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
