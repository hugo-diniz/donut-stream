#!/usr/bin/env python3
"""install.py [APK [DEST]] -- builds the game on Linux from the player's own APK, into DEST (default
~/.local/share/donut-stream).

    DEST/donut-stream     starts the game (also in the desktop's menu, unless --no-desktop)
    DEST/app/             the game, its settings, the town's state and the logs
    DEST/build/           converted code and compiled parts (about 1.5 GB), only needed to build again faster;
                          setup.log in it has everything this script and its tools said

Without an APK it asks what it needs to know (ask.py).

It can be run again at any time, after a stop or for an update: finished steps are skipped, and the player's own files
(settings.ini, the login, the town, the downloaded content) are never touched.

--server says what the game talks to, and so which APK it needs:
    springfield   Project Springfield's online server, with their APK (4.70.5). The default.
    local         a server on this computer, fully offline, with EA's own APK (4.69.5). The game's content (3.4 GB)
                  comes from EA's content server.
    http://...    a tsto-springfield server that already runs somewhere, a home server for instance; EA's own APK.

The compiler: clang and the development files of SDL2, OpenAL and cairo when they are installed; otherwise podman or
docker builds in a container (linux/Containerfile) and nothing is added to the system.

Exit code 0 done, 1 a problem the player can read (the last line, "PROBLEM: ..."), 2 a fault in this script.
"""
import argparse
import os
import platform
import shutil
import subprocess
import sys
import time
import traceback
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.dirname(HERE)
sys.path[:0] = [os.path.join(SOURCE, "setup"), HERE]  # setup's install.py, not this one
sys.dont_write_bytecode = True
import ask  # noqa: E402
import build as linux_build  # noqa: E402
import build_game  # noqa: E402
import install as setup  # noqa: E402

IMAGE = "donut-stream-build"
APP_ID = "donut-stream"
# The versions of setup/install.py; pip picks the files for this computer.
PACKAGES = ["pyelftools==0.33", "capstone==5.0.9", "pillow>=11", "certifi"]
SERVER_PACKAGES = ["blinker==1.9.0", "click==8.5.1", "flask==3.1.3", "flask-inflate==0.3", "itsdangerous==2.2.0",
                   "jinja2==3.1.6", "markupsafe>=3.0.2", "protobuf==7.36.2", "pyjwt==2.15.1", "werkzeug==3.1.9"]
LIBRARIES = {"libSDL2-2.0.so.0": "SDL2", "libopenal.so.1": "OpenAL Soft", "libcairo.so.2": "cairo"}
# The menu entry's right-click menu.
ACTIONS = (("Backup", "Back up the offline town", "--backup"), ("Check", "Check this computer", "--check"),
           ("Log", "Make a log to share", "--share-log"))
Problem, run = setup.Problem, setup.run


def has_compiler():
    if not all(shutil.which(t) for t in ("clang", "clang++", "ld.lld", "pkg-config")):
        return False
    return subprocess.run(["pkg-config", "--exists"] + linux_build.PACKAGES).returncode == 0


class Install(setup.Install):
    def __init__(self, a, report):
        super().__init__(a, report)
        self.python = os.path.join(self.app, "python", "bin", "python3")
        self.remote = a.server.rstrip("/") if a.server.startswith("http") else None
        # In the parent class "local" also means EA's own APK, which a server elsewhere needs too.
        self.local = a.server != "springfield"
        self.content = "work" if self.local else "work-springfield"

    def check(self):
        if platform.machine() != "x86_64":
            raise Problem("the game needs a 64-bit Intel or AMD processor")
        total, free = build_game.memory_mb()
        disk = shutil.disk_usage(self.dest).free >> 20
        self.report.log("%s, %d processors, memory %d MB (%d free), disk %d MB free" % (
            platform.platform(), os.cpu_count() or 0, total, free, disk))
        need = 0 if os.path.exists(os.path.join(self.build, "game", "arc_boot")) else setup.BUILD_MB
        need += 0 if os.path.isdir(os.path.join(self.app, self.content, "assets", "dlc")) else setup.CONTENT_MB
        if self.a.server == "local" and not os.path.exists(os.path.join(self.app, "content", "complete.txt")):
            need += setup.EA_CONTENT_MB
        if disk < need:
            raise Problem("there is not enough room on this disk: the game needs %.1f GB and %.1f GB is free" % (
                need / 1024, disk / 1024))
        run(self.report, [sys.executable, os.path.join(SOURCE, "setup", "from_apk.py"), self.a.apk, "--check"]
            + (["--vanilla"] if self.local else []), "the APK could not be read")
        if self.a.town and not os.path.isfile(self.a.town):
            raise Problem("the town file %s is not there" % self.a.town)

    def get_tools(self):
        self.make_python(None)
        self.report.progress(0.4)
        self.engine = None
        if self.a.build_in == "system" or (self.a.build_in == "auto" and has_compiler()):
            if not has_compiler():
                raise Problem("clang, lld, pkg-config and the development files of SDL2, OpenAL and cairo are needed")
            return
        self.engine = shutil.which("podman") or shutil.which("docker")
        if not self.engine:
            raise Problem("neither a compiler nor podman or docker is installed. Fedora: sudo dnf install podman. "
                          "Debian, Ubuntu: sudo apt install podman. Arch: sudo pacman -S podman")
        run(self.report, [self.engine, "build", "-t", IMAGE, HERE], "the build container could not be made")

    def make_python(self, _):
        """app/python: a virtual environment with the packages, for the converter here, the script mods and the local
        server later."""
        want = PACKAGES + (SERVER_PACKAGES if self.a.server == "local" else [])
        folder = os.path.join(self.app, "python")
        stamp = os.path.join(folder, "setup-made.txt")
        what = "\n".join([sys.version] + want)
        try:
            with open(stamp, encoding="utf-8") as f:
                if f.read() == what and subprocess.run([self.python, "-c", ""]).returncode == 0:
                    return
        except OSError:
            pass
        os.makedirs(self.app, exist_ok=True)
        run(self.report, [sys.executable, "-m", "venv", "--clear", folder],
            "Python could not make a virtual environment (Debian, Ubuntu: sudo apt install python3-venv)")
        run(self.report, [self.python, "-m", "pip", "install", "--disable-pip-version-check", "--no-input"] + want,
            "the Python packages could not be installed")
        with open(stamp, "w", encoding="utf-8") as f:
            f.write(what)

    def compile(self):
        out = os.path.join(self.build, "game")
        jobs = self.a.jobs or build_game.default_jobs()
        if self.engine:
            command = [self.engine, "run", "--rm", "--security-opt", "label=disable", "-e", "PYTHONDONTWRITEBYTECODE=1",
                       "-v", SOURCE + ":/src:ro", "-v", self.build + ":/build"]
            if os.path.basename(self.engine) == "docker":  # podman's root is the player already
                command += ["--user", "%d:%d" % (os.getuid(), os.getgid())]
            command += [IMAGE, "python3", "/src/linux/build.py", "/build/generated", "/build/game"]
        else:
            command = [sys.executable, os.path.join(HERE, "build.py"), self.generated, out]
        log = os.path.join(self.build, "setup.log")
        start = os.path.getsize(log)

        def compiled():
            with open(log, encoding="utf-8", errors="replace") as f:
                f.seek(start)
                said = [x for x in f if " compiled " in x and x.rstrip().endswith("%")]
            return 0.97 * int(said[-1].split()[-2]) / 100 if said else 0
        run(self.report, command + ["--jobs", str(jobs)], "the game could not be compiled", compiled)
        self.exe = os.path.join(out, "arc_boot")

    def profile(self, name, text):
        path = os.path.join(self.app, "profiles", name + ".ini")
        if self.a.update and self.remote and os.path.exists(path):
            return  # the player may have changed it since
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".new", "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(path + ".new", path)
        if self.a.update and os.path.exists(os.path.join(self.app, "profiles", "current.txt")):
            return
        with open(os.path.join(self.app, "profiles", "current.txt"), "w", encoding="ascii") as f:
            f.write(name + "\n")

    def assemble(self):
        src = lambda *p: os.path.join(SOURCE, *p)  # noqa: E731
        for n in ("play.py", "extras.py", "update.py"):
            self.put(src("linux", n), "app", n)
        self.put(src("settings-default.ini"), "app", "settings-default.ini")
        if self.remote:
            address = urllib.parse.urlsplit(self.remote)
            self.profile("server", "# Made by linux/install.py.\nName = %s\nServer = %s\nContent = %s/gameassets/\n"
                         "LocalServer = no\nRedirect = %s:%d\nAllow =\nWork = work\nLog = _play.log\nTraceNet = no\nOwn = yes\n"
                         % (address.netloc, self.remote, self.remote, address.hostname, address.port or 80))
        elif self.local:
            self.local_profile()
            self.profile("local", open(os.path.join(self.app, "profiles", "local.ini"), encoding="utf-8").read())
        else:
            with open(src("profiles", "springfield.ini"), encoding="utf-8") as f:
                self.profile("springfield", f.read())
        for n in ("mod_scripts.py", "sharp_splash.py", "tsto_server_fetch.py"):
            self.put(src("tools", n), "app", "tools", n)
        self.put(src("setup", "ea_content.py"), "app", "tools", "ea_content.py")
        for n in os.listdir(src("mods", "art")):
            if n.endswith(".png"):
                self.put(src("mods", "art", n), "app", "mods", "art", n)
        for n in ("0", "1"):
            self.put(src("mods", "art", "pictures", n), "app", "mods", "art", "pictures", n)
        self.put(src("LICENSE"), "LICENSE")
        # The game's scripts are not here yet. With this folder there, play.py and the game add the mods to them as
        # they arrive.
        os.makedirs(os.path.join(self.app, "mods", "overlay", "dlc"), exist_ok=True)
        run(self.report, [self.python, "-c", "import sys; from PIL import Image; i = Image.open(sys.argv[1]); "
                          "i.save(sys.argv[2] + '.png'); i.convert('RGBA').resize((128, 128)).save(sys.argv[2] + '.bmp')",
                          os.path.join(self.app, "tsto.ico"), os.path.join(self.app, "icon")],
            "the game's icon could not be converted")
        self.report.progress(0.5)
        for lib in self.missing_libraries():
            self.report.log("MISSING at run time: " + lib)
            print("still to install, the game needs it to run: %s" % lib)
        self.put(self.exe + ".map", "app", "stable", "arc_boot.map")
        self.put(self.exe, "app", "stable", "arc_boot")
        os.chmod(os.path.join(self.app, "stable", "arc_boot"), 0o755)
        window = os.path.join(os.path.dirname(self.exe), "launcher")
        self.put(window, "app", "stable", "launcher")
        os.chmod(os.path.join(self.app, "stable", "launcher"), 0o755)
        start = os.path.join(self.dest, "donut-stream")
        with open(start, "w", encoding="utf-8") as f:
            f.write('#!/bin/sh\n# Starts the game; "donut-stream --help" says what else it can do.\n'
                    'here=$(dirname "$(readlink -f "$0")")\nexec "$here/app/python/bin/python3" "$here/app/play.py" "$@"\n')
        os.chmod(start, 0o755)
        if self.a.desktop:
            self.menu_entry(start)
        self.keep_for_updates()

    def keep_for_updates(self):
        """What the update button needs to do all this again (update.py)."""
        kept = os.path.join(self.build, "player.apk")
        if os.path.abspath(self.a.apk) != kept:
            if os.path.exists(kept):
                os.remove(kept)
            try:
                os.link(self.a.apk, kept)
            except OSError:
                shutil.copyfile(self.a.apk, kept)
        with open(os.path.join(self.app, "installed.ini"), "w", encoding="utf-8") as f:
            f.write("# Made by linux/install.py, for updates.\nServer = %s\nBuildIn = %s\nDesktop = %s\n" % (
                self.a.server, self.a.build_in, "yes" if self.a.desktop else "no"))
        self.put(os.path.join(SOURCE, "VERSION"), "app", "version.txt")

    def missing_libraries(self):
        r = subprocess.run(["ldd", self.exe], capture_output=True, text=True)
        gone = [x.split()[0] for x in r.stdout.splitlines() if "not found" in x]
        return ["%s (%s)" % (LIBRARIES.get(n, n), n) for n in gone]

    def menu_entry(self, start):
        folder = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "applications")
        os.makedirs(folder, exist_ok=True)
        # In the Exec line, quotes and these characters are escaped (the Desktop Entry Specification).
        quoted = '"' + "".join("\\\\" + c if c in '"`$\\' else c for c in start).replace("%", "%%") + '"'
        with open(os.path.join(folder, APP_ID + ".desktop"), "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\nType=Application\nName=Donut Stream\nComment=The Simpsons: Tapped Out, native\n"
                    "Exec=%s\nIcon=%s\nTerminal=false\nCategories=Game;Simulation;\nStartupWMClass=%s\n"
                    "Actions=%s\n" % (quoted, os.path.join(self.app, "icon.png"), APP_ID,
                                      "".join(n + ";" for n, _, _ in ACTIONS)))
            for name, title, option in ACTIONS:
                f.write("\n[Desktop Action %s]\nName=%s\nExec=%s %s\n" % (name, title, quoted, option))

    def all(self):
        steps = [self.check, self.get_tools, self.from_apk, self.convert, self.compile, self.assemble]
        if self.a.server == "local":
            steps[5:5] = [self.server]
            steps.append(self.get_content)
        for number, step in enumerate(steps, 1):
            self.report.begin(number)
            step()
        self.report.end()


def main(argv=None):
    home = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    ap = argparse.ArgumentParser(description="Builds the game from your own APK.",
                                 epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("apk", nargs="?")
    ap.add_argument("dest", nargs="?", default=os.path.join(home, "donut-stream"))
    ap.add_argument("--server", default="springfield", metavar="springfield|local|http://...")
    ap.add_argument("--town", help="local: start from this town file (a backup) instead of a new town")
    ap.add_argument("--content-from", help="local: take the game's content from this folder where it is already")
    ap.add_argument("--build-in", choices=("auto", "system", "container"), default="auto")
    ap.add_argument("--jobs", type=int, default=0, help="files compiled at a time (default: by processors and memory)")
    ap.add_argument("--no-desktop", dest="desktop", action="store_false", help="no entry in the desktop's menu")
    ap.add_argument("--update", action="store_true", help=argparse.SUPPRESS)  # keeps the chosen server (update.py)
    a = ap.parse_args(argv)
    if not a.apk:
        if len(sys.argv) > 1 or argv is not None:
            ap.error("which APK? Without any option the installer asks")
        try:
            answers, settings, picture = ask.questions(SOURCE, a.dest)
            code = main(answers)
            if code == 0:
                ask.finish(os.path.abspath(answers[1]), settings, picture)
            return code
        except KeyboardInterrupt:
            print(ask.say("\nStopped.", "\nArrêté."))
            return 1
    if a.server not in ("springfield", "local") and not (
            a.server.startswith(("http://", "https://")) and urllib.parse.urlsplit(a.server).hostname):
        ap.error("--server is springfield, local or an address that starts with http://")
    if (a.town or a.content_from) and a.server != "local":
        ap.error("--town and --content-from are for --server local")
    a.apk, a.downloads, a.offline = os.path.abspath(a.apk), None, False
    a.town = a.town and os.path.abspath(a.town)
    a.content_from = a.content_from and os.path.abspath(a.content_from)
    dest = os.path.abspath(a.dest)
    if os.path.isdir(dest) and os.listdir(dest) and not os.path.isdir(os.path.join(dest, "build")):
        print("PROBLEM: %s already holds other files; choose an empty folder" % dest)
        return 1
    steps = setup.LOCAL_STEPS if a.server == "local" else setup.STEPS
    report = setup.Report(os.path.join(dest, "build"), False, steps)
    try:
        Install(a, report).all()
        report.log("done in %.0f s" % (time.monotonic() - report.start))
        print("done. Start the game with: %s" % os.path.join(dest, "donut-stream"))
        return 0
    except (Problem, build_game.BuildError) as e:
        text, code = str(e), 1
    except KeyboardInterrupt:
        text, code = "the setup was stopped", 1
    except Exception as e:
        report.log(traceback.format_exc())
        text, code = "the setup failed (%s: %s)" % (type(e).__name__, e), 2
    report.log("PROBLEM: " + text)
    print("PROBLEM: %s\nDetails: %s" % (text, report.file.name), flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
