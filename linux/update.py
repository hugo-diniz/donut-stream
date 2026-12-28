"""update.py -- looks for a new version of Donut Stream on GitHub and installs it (used by play.py).

The version is the file VERSION at the top of the repository. What was found goes into app/update.ini, which the game's
F1 settings show; their buttons write app/update-request, which Watch acts on while the game runs.
"""
import os
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import urllib.request

REPO = "hugo-diniz/donut-stream"
PAGE = "https://github.com/" + REPO
VERSION = "https://raw.githubusercontent.com/%s/main/VERSION" % REPO
SOURCE = "https://codeload.github.com/%s/tar.gz/refs/heads/main" % REPO


def number(text):
    """(1, 10, 0) for "1.10.0", None for anything else."""
    text = text.strip()
    return tuple(int(x) for x in text.split(".")) if re.fullmatch(r"\d{1,5}(\.\d{1,5}){1,3}", text) else None


def installed(app):
    try:
        with open(os.path.join(app, "version.txt"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def look(app, address=VERSION, timeout=8):
    """The version on GitHub ("" when it cannot be read), also written for the F1 settings."""
    try:
        with urllib.request.urlopen(address, timeout=timeout) as f:
            latest = f.read(100).decode("ascii", "replace").strip()
    except (OSError, ValueError):
        latest = ""
    latest = latest if number(latest) else ""
    path = os.path.join(app, "update.ini")
    with open(path + ".new", "w", encoding="utf-8") as f:
        f.write("Latest = %s\n" % latest)
    os.replace(path + ".new", path)
    return latest


def newer(latest, than):
    return bool(number(latest)) and number(latest) > (number(than) or (0,))


class Watch:
    """While the game runs: one look at GitHub, then the buttons of the F1 settings. wanted: an update was asked for."""

    def __init__(self, app, now=True):
        self.app, self.request, self.wanted = app, os.path.join(app, "update-request"), False
        for n in (self.request,) + ((os.path.join(app, "update.ini"),) if now else ()):
            if os.path.exists(n):
                os.remove(n)
        self.over = threading.Event()
        self.thread = threading.Thread(target=self.run, args=(now,), daemon=True)
        self.thread.start()

    def run(self, now):
        if now:
            look(self.app)
        while not self.over.wait(0.5):
            self.act()

    def act(self):
        try:
            with open(self.request, encoding="utf-8") as f:
                word = f.read().strip()
            os.remove(self.request)
        except OSError:
            return
        if word == "check":
            look(self.app)
        elif word == "update":
            self.wanted = True
        elif word == "page" and shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", PAGE], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)

    def stop(self):
        self.over.set()
        self.thread.join(1)
        self.act()  # the update button closes the game right after it asks
        return self.wanted


def install(app, tell, address=SOURCE):
    """Downloads the repository and runs its installer over this game. tell(percent, step) follows it. Raises
    RuntimeError with a sentence for the player; the game stays as it was then."""
    build = os.path.join(os.path.dirname(app), "build")
    apk, notes = os.path.join(build, "player.apk"), {}
    try:
        with open(os.path.join(app, "installed.ini"), encoding="utf-8") as f:
            notes = dict(x.strip().split(" = ", 1) for x in f if " = " in x)
    except OSError:
        pass
    if not os.path.isfile(apk) or "Server" not in notes:
        raise RuntimeError("the APK this game was made from is not kept here. Run install.sh once more")
    new, source = os.path.join(build, "source.new"), os.path.join(build, "source")
    shutil.rmtree(new, ignore_errors=True)
    os.makedirs(new)
    tell(0, "download")
    try:
        with urllib.request.urlopen(address, timeout=30) as f, tarfile.open(fileobj=f, mode="r|gz") as t:
            t.extractall(new, filter="data")
        top = os.path.join(new, os.listdir(new)[0])
        with open(os.path.join(top, "VERSION"), encoding="utf-8") as f:
            if not newer(f.read(), installed(app)):
                raise RuntimeError("there is no newer version on GitHub")
        shutil.rmtree(source, ignore_errors=True)
        os.rename(top, source)
    except (OSError, IndexError, tarfile.TarError) as e:
        raise RuntimeError("the new version could not be downloaded (%s)" % e) from e
    finally:
        shutil.rmtree(new, ignore_errors=True)
    command = [sys.executable if sys.prefix == sys.base_prefix else sys._base_executable, "-B",
               os.path.join(source, "linux", "install.py"), apk, os.path.dirname(app), "--server", notes["Server"],
               "--build-in", notes.get("BuildIn", "auto"), "--update"]
    if notes.get("Desktop") == "no":
        command.append("--no-desktop")
    proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace")
    problem = ""
    for line in proc.stdout:
        if m := re.match(r"\[(\d+)/(\d+)\] (.*): (\d+)%$", line.rstrip()):
            step, steps, what, percent = int(m[1]), int(m[2]), m[3], int(m[4])
            tell(int(100 * (step - 1 + percent / 100) / steps), what)
        elif line.startswith("PROBLEM: "):
            problem = line[9:].strip()
    proc.stdout.close()
    if proc.wait() != 0:
        raise RuntimeError(problem or "the installer stopped")
