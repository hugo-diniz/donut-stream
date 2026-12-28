"""What the Linux launcher (play.py) does beside starting the game: town backups, a check of the computer, a log that can
be shared, GameMode and MangoHud. Everything works on the app folder it is given and needs only Python itself."""
import ctypes
import hashlib
import os
import re
import shutil
import subprocess
import tarfile
import time
import urllib.parse
import urllib.request

LAUNCHER_INI = """\
# What the launcher does around the game. The game's own settings are in settings.ini (F1 in the game).

# Backups: how many copies of the offline towns are kept, one before and one after each session in which they changed.
# 0 = none are made.
Backups = 15
# GameMode: yes = asks Feral GameMode for full processor speed while the game runs (package gamemode).
GameMode = no
# MangoHud: yes = shows pictures a second and temperatures over the game (package mangohud).
MangoHud = no
# Launcher: no = the game starts at once, without the window with the servers (donut-stream --servers opens it).
Launcher = yes
"""


def set_line(path, key, value):
    """Changes one Key = value line of an ini file and leaves the rest as it is."""
    with open(path, encoding="utf-8-sig") as f:
        text = f.read()
    line = "%s = %s" % (key, value)
    text, found = re.subn(r"(?m)^%s[ \t]*=.*$" % re.escape(key), lambda _: line, text)
    if not found:
        text = text.rstrip("\n") + "\n" + line + "\n"
    with open(path + ".new", "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(path + ".new", path)


# --- the player's own servers ----------------------------------------------------------------------------------------

def server_address(text):
    """http://host:port out of what was typed; ValueError when it is no address."""
    text = text.strip().rstrip("/")
    url = urllib.parse.urlsplit(text if "://" in text else "http://" + text)
    if url.scheme not in ("http", "https") or not url.hostname or url.path or url.query or url.username \
            or not re.fullmatch(r"[A-Za-z0-9.-]+", url.hostname):
        raise ValueError(text)
    port = url.port or (443 if url.scheme == "https" else 80)
    return "%s://%s:%d" % (url.scheme, url.hostname, port), url.hostname, port


def server_profile(name, address):
    url, host, port = server_address(address)
    return ("# One of the player's own servers (the launcher's window writes this file).\nName = %s\nServer = %s\n"
            "Content = %s/gameassets/\nLocalServer = no\nRedirect = %s:%d\nAllow =\nWork = work\nLog = _play.log\n"
            "TraceNet = no\nOwn = yes\n" % (name, url, url, host, port))


# --- town backups ----------------------------------------------------------------------------------------------------

def town_files(app):
    towns = os.path.join(app, "towns")
    return sorted(os.path.relpath(os.path.join(d, n), towns) for d, _, names in os.walk(towns) for n in names)


def fingerprint(app):
    h = hashlib.sha256()
    for name in town_files(app):
        with open(os.path.join(app, "towns", name), "rb") as f:
            data = f.read()
        h.update(("%s\0%d\0" % (name, len(data))).encode("utf-8", "surrogateescape") + data)
    return h.hexdigest()[:12]


def backups(app):
    """The backups' file names, newest first."""
    folder = os.path.join(app, "town-backups")
    names = os.listdir(folder) if os.path.isdir(folder) else []
    return sorted((n for n in names if re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{12}\.tar\.gz", n)), reverse=True)


def backup(app, keep=None):
    """Copies the offline towns unless the newest backup has them as they are. Returns the new file's name or None.
    keep: how many backups stay (None = all)."""
    if not any(os.path.getsize(os.path.join(app, "towns", n)) for n in town_files(app)):
        return None
    mark, have = fingerprint(app), backups(app)
    if have and have[0].endswith("-%s.tar.gz" % mark):
        return None
    folder = os.path.join(app, "town-backups")
    os.makedirs(folder, exist_ok=True)
    stamp = time.time()
    while True:  # two in one second still sort in the order they were made
        name = "%s-%s.tar.gz" % (time.strftime("%Y%m%d-%H%M%S", time.localtime(stamp)), mark)
        if not have or name[:15] > have[0][:15]:
            break
        stamp += 1
    part = os.path.join(folder, name + ".part")
    with tarfile.open(part, "w:gz") as tar:
        tar.add(os.path.join(app, "towns"), "towns")
    os.replace(part, os.path.join(folder, name))
    if keep:
        for old in backups(app)[keep:]:
            os.remove(os.path.join(folder, old))
    return name


def restore(app, name):
    """Puts a backup's towns in place of the present ones, which are backed up first. Returns that backup's name."""
    if name not in backups(app):
        raise ValueError("there is no backup %r" % name)
    towns, new, old = (os.path.join(app, n) for n in ("towns", "towns-restoring", "towns-replaced"))
    if not os.path.isdir(towns) and os.path.isdir(old):  # a restore was cut off between the two renames
        os.rename(old, towns)
    shutil.rmtree(new, ignore_errors=True)
    with tarfile.open(os.path.join(app, "town-backups", name)) as tar:
        tar.extractall(new, filter="data")
    before = backup(app)
    shutil.rmtree(old, ignore_errors=True)
    if os.path.isdir(towns):
        os.rename(towns, old)
    os.rename(os.path.join(new, "towns"), towns)
    shutil.rmtree(new, ignore_errors=True)
    shutil.rmtree(old, ignore_errors=True)
    return before


# --- a log to share --------------------------------------------------------------------------------------------------

def redact(text, home=None):
    """The log without what identifies the player: sign-in tokens, account ids, addresses and the home folder's name."""
    home = home or os.path.expanduser("~")
    if len(home) > 1:
        text = text.replace(home, "~")
    text = re.sub(r"[\w.+-]+(?:@|%40)[\w-]+(?:\.[\w-]+)+", "<email>", text)
    text = re.sub(r"(?i)\b(bearer|basic)\s+[^\s\"'<>]{8,}", r"\1 <hidden>", text)  # colons too: EA's are AT0:2.0:...
    text = re.sub(r"\b[A-Z]{2}\d:\d\.\d:[^\s\"'&,;<>)}\]]+", "<token>", text)  # one of those, wherever it is
    # name=value, name: value, "name": "value" and <name>value</name>
    secret = (r"[\w-]*(?:token|secret|password|passwd|session|signature|cookie|auth_params|authorization|authcode|"
              r"(?:user|player|persona|pid|account|android|device|advertising|mayhem|nucleus|town|land)[_-]?id)")
    text = re.sub(r"(?i)(\b%s\b[\"']?\s*(?:[=:]|%%3D)\s*[\"']?)(?!<|(?:bearer|basic) <)[^\s\"'&,;<>)}\]]+" % secret,
                  r"\1<hidden>", text)
    text = re.sub(r"(?i)(<(%s)>)[^<]*(</\2>)" % secret, r"\1<hidden>\3", text)
    text = re.sub(r"\b[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}\b", "<token>", text)  # a JWT
    text = re.sub(r"\b[A-Za-z0-9_-]*(?=[A-Za-z_-]*\d)(?=[\d_-]*[A-Za-z])[A-Za-z0-9_-]{40,}", "<long-id>", text)
    return re.sub(r"(?<![\w.#])\d{11,20}(?![\w.])", "<number>", text)


def share_log(app, log, out):
    with open(log, encoding="utf-8", errors="replace") as f:
        text = f.read()
    with open(out, "w", encoding="utf-8") as f:
        f.write(redact(text))


# --- the check -------------------------------------------------------------------------------------------------------

def loads(library):
    try:
        ctypes.CDLL(library)
        return True
    except OSError:
        return False


def server_answers(server):
    try:
        with urllib.request.urlopen(server.rstrip("/") + "/probe", timeout=3):
            return True
    except (OSError, ValueError):
        return False


def examine(app, profile, ini):
    """(state, what, advice) for each thing the game needs; state is ok, note or PROBLEM."""
    rows = []

    def row(good, what, advice, bad="PROBLEM"):
        rows.append(("ok" if good else bad, what, "" if good else advice))
    work = os.path.join(app, profile.get("Work") or "work")
    for what, path in (("the game", os.path.join(app, "stable", "arc_boot")), ("its files", work),
                       ("the game's library", os.path.join(app, "lib-shipped", "arm64-v8a", "libscorpio.so"))):
        row(os.path.exists(path), what, "%s is missing: run linux/install.py again" % path)
    for name, what in (("libSDL2-2.0.so.0", "SDL2 (window)"), ("libopenal.so.1", "OpenAL Soft (sound)"),
                       ("libcairo.so.2", "cairo (F1 panel)"), ("libGL.so.1", "OpenGL")):
        row(loads(name), what, "%s is not installed" % name)
    row(shutil.which("ffmpeg"), "ffmpeg (videos)", "not installed: videos are skipped", "note")
    row(shutil.which("kdialog") or shutil.which("zenity"), "kdialog or zenity (lists)",
        "neither is installed: the game's lists cannot open", "note")
    row(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"), "a screen", "no desktop session was found")
    for key, command in (("GameMode", "gamemoderun"), ("MangoHud", "mangohud")):
        if ini.get(key) == "yes":
            row(shutil.which(command), key, "it is on in launcher.ini, but %s is not installed" % command, "note")
    free = shutil.disk_usage(app).free >> 20
    row(free > 1024, "disk space", "only %d MB is free" % free)
    server = profile.get("Server", "")
    if profile.get("LocalServer") == "yes":
        row(os.path.exists(os.path.join(app, "tools", "tsto_server_fetch.py")) and
            os.path.isdir(os.path.join(app, "server")), "the local server",
            "it is not installed: run linux/install.py with --server local")
    elif profile.get("Redirect"):
        row(server_answers(server), "the server " + server, "it does not answer")
    return rows


# --- around the game -------------------------------------------------------------------------------------------------

def wrapped(command, ini):
    """The game's command with the helpers launcher.ini asks for, as far as they are installed."""
    if ini.get("MangoHud") == "yes" and shutil.which("mangohud"):
        command = ["mangohud", "--dlsym"] + command
    if ini.get("GameMode") == "yes" and shutil.which("gamemoderun"):
        command = ["gamemoderun"] + command
    return command


def open_folder(path):
    subprocess.Popen(["xdg-open", path], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
