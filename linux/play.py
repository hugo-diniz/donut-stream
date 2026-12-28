#!/usr/bin/env python3
"""play.py [PROFILE] [--dry-run] -- starts the game against a server profile. The Linux side of play.ps1 and run-tsto.bat;
the reasons behind the ARC_ settings are written down there.

Without PROFILE it plays the current one (app/profiles/current.txt). --use PROFILE makes another one current, --profiles
lists them. --dry-run prints the settings and starts nothing. Settings are in app/settings.ini, or F1 in the game.

--check looks for what is missing, --share-log writes a copy of the last log without tokens and ids, and --backup,
--backups and --restore look after the offline towns (extras.py). app/launcher.ini has the launcher's own settings.
"""
import argparse
import fcntl
import hashlib
import io
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import threading
import time
import urllib.parse
import urllib.request
import zipfile
import zlib

T = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, T)
sys.dont_write_bytecode = True
import extras  # noqa: E402
import update  # noqa: E402

TITLE = "The Simpsons: Tapped Out (Donut Stream)"


def at(*parts):
    return os.path.join(T, *parts)


def notice(text):
    """Something the player should see even when the game was started from the menu."""
    print(text, flush=True)
    if sys.stdout.isatty():
        return
    for command in (["kdialog", "--title", TITLE, "--msgbox", text],
                    ["zenity", "--info", "--no-markup", "--title=" + TITLE, "--text=" + text]):
        if shutil.which(command[0]):
            subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
            return


def read_ini(path):
    out = {}
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and line.find("=") > 0:
                key, value = line.split("=", 1)
                out[key.strip()] = value.strip()
    return out


def profiles():
    return sorted(n[:-4] for n in os.listdir(at("profiles")) if n.endswith(".ini"))


def current_profile():
    try:
        with open(at("profiles", "current.txt"), encoding="ascii") as f:
            name = f.readline().strip()
    except OSError:
        name = ""
    if name in profiles():
        return name
    if not profiles():
        sys.exit("there is no server profile in %s (run linux/install.py)" % at("profiles"))
    return profiles()[0]


def settings_env(s):
    """settings.ini as the game's environment; a missing or odd value leaves the game's own default."""
    env = {}

    def words(key, name, table):
        if s.get(key) in table:
            env[name] = table[s[key]]

    def matches(key, name, pattern):
        if re.fullmatch(pattern, s.get(key, "")):
            env[name] = s[key]
    matches("Font", "ARC_FONT", "helvetica|game")
    if "MouseStraightToUI" in s:
        env["ARC_MOUSE_UI"] = "1" if s["MouseStraightToUI"] == "yes" else "0"
    for key, name in {
            "RightClickMove": "ARC_RIGHT_CLICK_MOVE", "WasdPan": "ARC_PAN", "JobListTop": "ARC_JOBLIST_TOP",
            "StoreOpenLeft": "ARC_STORE_OPEN_LEFT", "ZoomMemory": "ARC_ZOOM_MEMORY",
            "ConsolidateDrops": "ARC_CONSOLIDATE_DROPS", "AutoCollectDrops": "ARC_AUTO_COLLECT_DROPS",
            "MuteMerrymakers": "ARC_MUTE_MERRYMAKERS", "CensusButton": "ARC_CENSUS_BUTTON",
            "IconsQuest": "ARC_INDICATOR_SCALE_QUEST", "IconsJob": "ARC_INDICATOR_SCALE_JOB",
            "IconsBuilding": "ARC_INDICATOR_SCALE_BUILDING", "IconsGround": "ARC_INDICATOR_SCALE_GROUND",
            "IconsLand": "ARC_INDICATOR_SCALE_LAND"}.items():
        if key in s:
            env[name] = "0" if s[key] == "no" else "1"
    if s.get("SkipLoginScreen") == "yes":
        env["ARC_SKIP_TITLE"] = "1"
    else:
        env["ARC_SKIP_TITLE"], env["ARC_NO_AUTO_CONTINUE"] = "0", "1"
    limits = {"vanilla": ("0.6", "1.4"), "recommended": ("0.3", "1.5"),
              "custom": (s.get("ZoomMin"), s.get("ZoomMax"))}.get(s.get("ZoomLimits"), (None, None))
    for name, value in zip(("ARC_ZOOM_MIN", "ARC_ZOOM_MAX"), limits):
        if value:
            env[name] = value
    if "IndicatorClickMargins" in s:
        env["ARC_INDICATOR_HIT_MARGINS"] = s["IndicatorClickMargins"]
    if "ShrinkIndicatorsWithZoom" in s:
        env["ARC_INDICATOR_SCALE"] = {"no": "0", "custom": "custom"}.get(s["ShrinkIndicatorsWithZoom"], "1")
    if "SmoothEdges" in s:
        env["ARC_RENDER_SCALE"] = s["SmoothEdges"] if s["SmoothEdges"] in ("1.5", "2", "auto") else "1"
    words("SharpenPicture", "ARC_SHARPEN", {"off": "0", "normal": "0.4", "strong": "1"})
    if "WheelZoomSpeed" in s:
        v = s["WheelZoomSpeed"]
        env["ARC_ZOOM_SPEED"] = {"slow": "1.05", "fast": "1.2"}.get(v, v if re.fullmatch(r"[12](\.\d+)?", v) else "1.1")
    if s.get("StoreLayout") == "enhanced":
        per_row = s.get("StoreCardsPerRow", "")
        env["ARC_STORE_GRID"] = (per_row if re.fullmatch("[3-8]", per_row) else "4") + "x3"
    matches("StoreUISize", "ARC_STORE_UI_SIZE", r"5\d|[6-9]\d|100")
    for part in ("Bar", "Round", "Bottom", "Tasks"):
        matches("HudSize" + part, "ARC_HUD_SIZE_" + part.upper(), r"[5-9]\d|1\d\d|200")
    matches("StoreSort", "ARC_STORE_SORT_BY", "store|low|high|newest|name|cashhour|xphour")
    matches("StoreFilters", "ARC_STORE_FILTERS", "[A-Za-z0-9_,:]+")
    words("JobList", "ARC_JOB_LIST", {"enhanced": "1"})
    matches("JobListCannot", "ARC_JOB_LIST_CANNOT", "show|hide")
    matches("CensusSort", "ARC_CENSUS_SORT", "idle|idle-last|name|time")
    matches("JobListSort", "ARC_JOB_LIST_SORT", "game|time|hour")
    words("JobListAtIdle", "ARC_JOB_LIST_CORNER", {"yes": "1", "button": "button"})
    return env


def numeric(address):
    """HOST:PORT with the host as an IPv4 address, which is what the redirect takes."""
    host, _, port = address.rpartition(":")
    try:
        return "%s:%s" % (socket.gethostbyname(host), port)
    except OSError as e:
        sys.exit("the server %s was not found (%s)" % (host, e))


def profile_env(p, work):
    env = {"ARC_SERVER": p["Server"], "ARC_STAGE_CONSOLE": "1", "ARC_SLOW_FRAME_MS": "1000", "ARC_STALL_SECONDS": "10",
           "ARC_DUMP_REQUEST": at("_dump.request")}
    if p.get("Content"):
        env["ARC_CONTENT_URL"] = p["Content"]
    if p.get("Redirect"):
        env["ARC_SERVER_REDIRECT"] = numeric(p["Redirect"])
    if p.get("Allow"):
        env["ARC_TLS_ALLOW"] = p["Allow"]
    for key, name in {"TraceNet": "ARC_TRACE_NET", "GameLogFull": "ARC_GAME_LOG_FULL", "TlsTrace": "ARC_TLS_TRACE",
                      "NexusProbe": "ARC_NEXUS_PROBE"}.items():
        if p.get(key) == "yes":
            env[name] = "1"
    if p.get("NexusProbe") == "yes":
        env["ARC_TRACE_PLAYERID"] = "1"
    if p.get("AutoContinue") == "no":
        env["ARC_NO_AUTO_CONTINUE"] = "1"
    if p.get("StackOn"):
        env["ARC_STACK_ON"] = p["StackOn"]
    if p.get("AppVersion"):
        env["ARC_APP_VERSION"] = p["AppVersion"]
    env.update({k: v for k, v in p.items() if k.startswith("ARC_")})
    if "ARC_INIT_META" in env:
        env["ARC_INIT_META"] = at(*env["ARC_INIT_META"].replace("\\", "/").split("/"))
    return env


def game_env(given):
    """What run-tsto.bat sets, for whatever given (the environment so far) does not have."""
    env = {
        "ARC_WINDOW_TITLE": TITLE, "ARC_WINDOW_ICON": at("icon.bmp"), "ARC_WINDOW_STATE": at("window.ini"),
        "ARC_PATH_MAP": "/system/etc/security/cacerts=" + at("cacerts-android"),
        "ARC_FIELD_screenOverride": "3", "ARC_APP_VERSION": "4.69.0",
        "ARC_JNI_getSellId": "857120", "ARC_JNI_getNexusClientId": "simpsons4-android-client",
        "ARC_JNI_getNexusClientSecret":
            "D0fpQvaBKmAgBRCwGPvROmBf96zHnAuZmNepQht44SgyhbCdCfFgtUTdCezpWpbRI8N6oPtb38aOVg2y",
        "ARC_PREF_androidId": "a1b2c3d4e5f60718", "ARC_PREF_platform": "android", "ARC_PREF_systemVersion": "9",
        "ARC_LEAK_FREE": "1", "ARC_LEAK_AFTER_LOAD": "300", "ARC_QUARANTINE_MB": "256", "ARC_FONT_REBUILD_AFTER_LOAD": "1",
        "ARC_PREF_play_music": "true", "ARC_PREF_play_sfx": "true", "ARC_PREF_slider_music": "1.0",
        "ARC_PREF_slider_sfx": "1.0", "ARC_ZERO_HEAP": "1", "ARC_PURE_VIRTUAL": "skip",
        "ARC_JNI_ABSENT": "retrieveSkuInformation", "ARC_SCREEN_W": "1920", "ARC_SCREEN_H": "1080",
        # Wayland and X11 find the window's menu entry, and so its icon, by this name.
        "SDL_VIDEO_WAYLAND_WMCLASS": "donut-stream", "SDL_VIDEO_X11_WMCLASS": "donut-stream",
        "SDL_APP_ID": "donut-stream", "SDL_APP_NAME": "Donut Stream",
    }
    if "ARC_INIT_META" not in given:
        env.update({"ARC_PREF_ServerEnvironment": "prod", "ARC_PREF_MHClientVersion": "4.69.0",
                    "ARC_PREF_ServerAPIVersion": "1.0.0", "ARC_PREF_Region": "US", "ARC_PREF_SubPlatform": "android",
                    "ARC_PREF_SellId": "857120", "ARC_PREF_NetworkRetryTimerMS": "5000"})
    for off, name in {"ARC_NO_LEAK_FREE": "ARC_LEAK_FREE", "ARC_NO_LEAK_AFTER_LOAD": "ARC_LEAK_AFTER_LOAD",
                      "ARC_NO_FONT_REBUILD": "ARC_FONT_REBUILD_AFTER_LOAD", "ARC_NO_ZERO_HEAP": "ARC_ZERO_HEAP",
                      "ARC_NO_PURE_VIRTUAL": "ARC_PURE_VIRTUAL", "ARC_NO_JNI_ABSENT": "ARC_JNI_ABSENT"}.items():
        if off in given:
            del env[name]
    if "ARC_PORTRAIT_DIR" not in given:
        r = subprocess.run(["xdg-user-dir", "PICTURES"], capture_output=True, text=True) \
            if shutil.which("xdg-user-dir") else None
        folder = r.stdout.strip() if r else ""
        env["ARC_PORTRAIT_DIR"] = os.path.join(folder or os.path.expanduser("~/Pictures"), "Donut Stream")
    env = {k: v for k, v in env.items() if k not in given}
    size = {**env, **given}
    env["ARC_FIELD_width"], env["ARC_FIELD_height"] = size["ARC_SCREEN_W"], size["ARC_SCREEN_H"]
    if "ARC_WINDOW" not in given:
        env["ARC_WINDOW"] = "%sx%s" % (size["ARC_SCREEN_W"], size["ARC_SCREEN_H"])
    if size["ARC_SKIP_TITLE"] != "0":
        env["ARC_NO_AUTO_CONTINUE"] = "1"
    elif "ARC_NO_AUTO_CONTINUE" not in given and "ARC_AUTO_CONTINUE" not in given:
        env["ARC_AUTO_CONTINUE"] = "30"
    return env


def game_command(env, work):
    """The order is Android's, and none of it is optional (run-tsto.bat says why)."""
    b, j, n = "Java_com_bight_android_jni_BGCoreJNIBridge_", "Java_com_ea_simpsons_ScorpioJNI_", "self:com.ea.nimble.cpp."
    size = "%s,%s" % (env["ARC_SCREEN_W"], env["ARC_SCREEN_H"])
    start = "strfile:" + env["ARC_INIT_META"] if "ARC_INIT_META" in env else "str:" + work
    entries = [(b + "init", "obj"), (b + "OGLESInit", size), (b + "OGLESResize", size), (j + "init", start),
               (j + "LifecycleOnCreate", None), (j + "LifecycleStart", "1"), (j + "LifecycleResume", None),
               (b + "resume", None), ("0x12c89dc", None)]
    entries += [("0x17dd654", n + x) for x in (
        "tracking.applifecycleeventlogger", "tracker.pin", "trackingservice", "nexus.socialsharing",
        "authenticator.anonymous", "nexus.eaaccount", "nexusservice", "networkclientmanager", "networkservice",
        "agecomplianceservice")]
    entries += [("0x17dd934", n + x) for x in (
        "networkservice", "networkclientmanager", "nexusservice", "authenticator.anonymous", "trackingservice")]
    command = [at("stable", "arc_boot"), "--window", "--loop", "--assets=" + os.path.join(work, "assets")]
    for name, args in entries:
        command.append("--entry=" + name)
        if args is not None:
            command.append("--args=" + args)
    if env["ARC_SKIP_TITLE"] == "0" and "ARC_NO_AUTO_CONTINUE" not in env:
        for name, frame in (("pointerPressed", 70), ("pointerReleased", 72)):
            command += ["--entry=" + b + name, "--args=640,360,0", "--entry-at=frame:%d" % frame]
    return command + shlex.split(env.get("ARC_RUN_ARGS", "")) + [env["ARC_LIBRARY"]]


# --- the script mods -------------------------------------------------------------------------------------------------

def scripts_newest(assets):
    """The game scripts' folder downloaded last, and all of them."""
    main = os.path.join(assets, "dlc", "Main")
    names = [n for n in os.listdir(main) if n.startswith("gamescripts-r")] if os.path.isdir(main) else []

    def when(n):
        f = os.path.join(main, n, "1")
        return os.path.getmtime(f if os.path.exists(f) else os.path.join(main, n))
    return max(names, key=when, default=None), names


def mod_scripts(folder, flags, log):
    command = [sys.executable, "-I", at("tools", "mod_scripts.py"), folder] + flags
    r = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                       errors="replace")
    with open(at(log), "w", encoding="utf-8") as f:
        f.write(r.stdout)
    return r.returncode == 0, r.stdout.splitlines()


def overlay_env(assets, no_winter):
    """Brings the modded copies of the game's scripts up to date and names the one to use."""
    newest, names = scripts_newest(assets)
    with open(at("tools", "mod_scripts.py"), encoding="utf-8") as f:
        version = re.search(r"(?m)^MODS_VERSION = (\d+)", f.read()).group(1) + "+census2"
    base = ["--store-settings", "--census-hall"]
    where = "--assets=" + assets
    plain, green = at("mods", "overlay"), at("mods", "overlay-nowinter")
    if no_winter and newest and not os.path.isdir(os.path.join(green, "dlc")):
        print("NoWinter: making the snow-free town (once, about 30 seconds)...", flush=True)
        new = green + "-build"
        shutil.rmtree(new, ignore_errors=True)
        ok, _ = mod_scripts(new, base + ["--no-winter", "--current-only", where], "_nowinter_build.log")
        if ok and os.path.isdir(os.path.join(new, "dlc")):
            shutil.rmtree(green, ignore_errors=True)
            os.rename(new, green)
        else:
            notice("NoWinter is on, but the snow-free town could not be made, so this start keeps the winter look. "
                   "Details: " + at("_nowinter_build.log"))
    failed, skipped = [], []
    for folder, extra in ((plain, []), (green, ["--no-winter"])):
        if not newest or not os.path.isdir(os.path.join(folder, "dlc")):
            continue
        want = {newest}
        try:
            with open(os.path.join(folder, "scripts_used.txt"), encoding="utf-8") as f:
                want |= {x.strip() for x in f} & set(names)
        except OSError:
            pass
        lacks = lambda: [n for n in sorted(want) if not os.path.isdir(os.path.join(folder, "dlc", "Main", n))]  # noqa: E731,B023
        try:
            with open(os.path.join(folder, "mods_version.txt"), encoding="utf-8") as f:
                has = f.readline().strip()
        except OSError:
            has = "1"
        if has == version and not lacks():
            continue
        print("updating the mods in the game's scripts (%s)..." % os.path.basename(folder), flush=True)
        _, said = mod_scripts(folder, base + extra + ["--new-scripts-only", "--current-only", where], "_mod_update.log")
        failed += lacks()
        skipped += [m.group(1).strip() for m in (re.match(r"MOD SKIPPED: ([^(]+)", x) for x in said) if m]
    if failed:
        notice("The mods could not be added to the game's scripts %s. The game starts without the script mods. "
               "Details: %s" % (", ".join(sorted(set(failed))), at("_mod_update.log")))
    if skipped:
        notice("These mods do not fit the server's new game scripts and are left out; everything else works: %s"
               % ", ".join(sorted(set(skipped))))
    fetch_larger(assets)
    sharp_splashes(assets, (plain, green))
    use, extra = (green, ["--no-winter"]) if no_winter and os.path.isdir(os.path.join(green, "dlc")) else (plain, [])
    if not os.path.isdir(os.path.join(use, "dlc")):
        return {}
    again = [sys.executable, "-I", at("tools", "mod_scripts.py"), use] + base + extra + [
        "--current-only", "--new-scripts-only", where]
    return {"ARC_ASSET_OVERLAY": use, "ARC_OVERLAY_REFRESH_CMD": shlex.join(again),
            "ARC_OVERLAY_REFRESH_LOG": at("_mod_update_live.log")}


# Packages the server replaced by smaller pictures, and the larger ones it still has: (what the game downloads, the
# larger one, its SHA-256). The Christmas title screen is 1422 x 800 in the first and 2731 x 1536 in the second.
CONTENT = "https://cdn.projectspringfield.com/static/"
LARGER = (("splash_XMAS2015/core-splashes-large-r1797126658", "splash_XMAS2015/core-splashes-large-r1796873897",
           "d8e38e472b85250719951a1dac0499a30ea9e7d45267aabbb468bed97782c9c2"),)


def fetch_larger(assets, packages=LARGER, content=CONTENT):
    """Downloads the larger pictures of a package the game has, once. Without them the game looks as the server sent it."""
    for has, larger, digest in packages:
        there, target = (os.path.join(assets, "dlc", *n.split("/")) for n in (has, larger))
        if not os.path.isfile(os.path.join(there, "1")) or os.path.isdir(target):
            continue
        print("downloading sharper pictures (%s)..." % larger, flush=True)
        part = target + ".part"
        try:
            with urllib.request.urlopen(content + larger + ".zip", timeout=15) as f:
                data = f.read(200 << 20)
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError("not the expected file")
            shutil.rmtree(part, ignore_errors=True)
            os.makedirs(part)
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for n in ("0", "1"):
                    with open(os.path.join(part, n), "wb") as out:
                        out.write(z.read(n))
            os.rename(part, target)
        except (OSError, ValueError, KeyError, zipfile.BadZipFile) as e:
            print("not downloaded, the smaller ones stay: %s" % e, flush=True)


def sharp_splashes(assets, overlays):
    """A loading screen the server sent again with smaller pictures keeps the larger ones (tools/sharp_splash.py)."""
    dlc, groups = os.path.join(assets, "dlc"), {}
    for group in os.listdir(dlc) if os.path.isdir(dlc) else []:
        folder = os.path.join(dlc, group)
        for n in os.listdir(folder) if os.path.isdir(folder) else []:
            if re.fullmatch(r"core-splashes-.*-r\d+", n):
                groups.setdefault((group, re.sub(r"-r\d+$", "", n)), []).append(os.path.join(group, n))
    several = [p for g in groups.values() if len(g) > 1 for p in g]
    for folder in overlays:
        if os.path.isdir(os.path.join(folder, "dlc")) and any(
                not os.path.isdir(os.path.join(folder, "dlc", p)) for p in several):
            with open(at("_splash_update.log"), "w", encoding="utf-8") as f:
                subprocess.run([sys.executable, "-I", at("tools", "sharp_splash.py"), folder, "--assets=" + assets],
                               stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT)


# --- the local server ------------------------------------------------------------------------------------------------

def answers(server):
    try:
        with urllib.request.urlopen(server.rstrip("/") + "/probe", timeout=3):
            return True
    except OSError:
        return False


def start_server(server):
    """Starts the server on this computer unless one answers already. Returns the process to stop afterwards."""
    if answers(server):
        return None
    print("starting the local server...", flush=True)
    with open(at("_server-play.log"), "w", encoding="utf-8") as log:
        proc = subprocess.Popen([sys.executable, "-u", at("tools", "tsto_server_fetch.py")], cwd=at("server"),
                                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    for _ in range(60):
        time.sleep(0.25)
        if answers(server):
            return proc
        if proc.poll() is not None:
            break
    stop(proc)
    notice("The local server did not start. Details: " + at("_server-play.log"))
    sys.exit(1)


def stop(proc):
    """The process this script started, and what that one started."""
    if proc and proc.poll() is None:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)


def first_settings():
    """The first start: the picture made for a large screen, and the whole screen at its own resolution (F11 leaves it)."""
    with open(at("settings-default.ini"), encoding="utf-8-sig") as f:
        text = f.read()
    for key, value in (("SmoothEdges", "auto"), ("SharpenPicture", "normal")):
        text = re.sub(r"(?m)^%s = .*$" % key, "%s = %s" % (key, value), text)
    with open(at("settings.ini"), "w", encoding="utf-8") as f:
        f.write(text)
    if not os.path.exists(at("window.ini")):
        with open(at("window.ini"), "w", encoding="utf-8") as f:
            f.write("fullscreen = 1\n")


def take_lock():
    """One game at a time: two would write the same town and the same log. None when it runs already."""
    lock = open(at("_running.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        return None
    return lock


def launcher_settings():
    if not os.path.exists(at("launcher.ini")):
        with open(at("launcher.ini"), "w", encoding="utf-8") as f:
            f.write(extras.LAUNCHER_INI)
    return read_ini(at("launcher.ini"))


def keep_town(ini):
    """The automatic backup. A failure is told, never a reason not to play."""
    keep = ini.get("Backups", "15")
    keep = int(keep) if keep.isdecimal() else 15
    if keep:
        try:
            name = extras.backup(T, keep)
            if name:
                print("town backed up: " + name, flush=True)
        except OSError as e:
            notice("The town could not be backed up: %s" % e)


def town_command(a):
    names = extras.backups(T)
    if a.backups:
        for i, n in enumerate(names, 1):
            print("%3d  %s-%s-%s %s:%s:%s" % (i, n[:4], n[4:6], n[6:8], n[9:11], n[11:13], n[13:15]))
        if not names:
            print("there are no town backups")
        return 0
    if a.restore is not None and not 1 <= a.restore <= len(names):
        notice("There is no backup number %d (--backups lists them)." % a.restore)
        return 1
    lock = take_lock()
    if not lock:
        notice("Close the game first.")
        return 1
    try:
        if a.backup:
            name = extras.backup(T)
            notice("Town backed up: %s" % at("town-backups", name) if name else
                   "Nothing new to back up: the newest backup has the town as it is, or there is no offline town.")
            return 0
        before = extras.restore(T, names[a.restore - 1])
        notice("The town of backup %d is back.%s" % (a.restore, " The one it replaced is now backup 1." if before else ""))
    except (OSError, ValueError, EOFError, zlib.error, tarfile.TarError) as e:
        notice("That did not work: %s" % e)
        return 1
    return 0


# --- the window before the game ---------------------------------------------------------------------------------------

EA_LIBRARY = "ae7c33fa363f0ca4fa85fd6cc60560f2b1a46386dce2492d3fa8a0da713c648e"  # setup/from_apk.py's LOCAL_SHA256
PS_LIBRARY = "162772cd6ec9d6e9ac1bc55995c357888d918d21e80541b0ecde470b4132cf64"  # and its LIBRARY_SHA256
FRENCH = (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "").startswith("fr")


def say(english, french):
    return french if FRENCH else english


def is_springfield(p):
    return "ARC_INIT_META" in p


def fits(p, library):
    """Project Springfield's game talks to its own server only, and EA's to all the others."""
    return library not in (EA_LIBRARY, PS_LIBRARY) or is_springfield(p) == (library == PS_LIBRARY)


def reachable(p):
    url = urllib.parse.urlsplit(p.get("Server", ""))
    try:
        port = url.port or (443 if url.scheme == "https" else 80)
        with socket.create_connection((url.hostname, port), 4):
            return True
    except (OSError, ValueError, TypeError):
        return False


def backdrop():
    """The player's picture (app/background.jpg, .png or .webp) as the PNG the window reads, or None."""
    for n in ("background.png", "background.jpg", "background.jpeg", "background.webp"):
        if os.path.exists(at(n)):
            made = at("_background.png")
            try:
                if not os.path.exists(made) or os.path.getmtime(made) < os.path.getmtime(at(n)):
                    from PIL import Image
                    picture = Image.open(at(n)).convert("RGB")
                    picture.thumbnail((2560, 2560))
                    picture.save(made)
                return made
            except (OSError, ImportError, ValueError) as e:
                print("the background picture could not be read: %s" % e, flush=True)
    return None


def choose_server(name):
    """Shows the servers. Returns the profile to play, None when the window was closed, name when it cannot open."""
    window = at("stable", "launcher")
    if not os.path.exists(window) or not (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
        return name
    with open(at("lib-shipped", "arm64-v8a", "libscorpio.so"), "rb") as f:
        library = hashlib.sha256(f.read()).hexdigest()
    env = {**os.environ, "SDL_VIDEO_WAYLAND_WMCLASS": "donut-stream", "SDL_VIDEO_X11_WMCLASS": "donut-stream",
           "SDL_APP_ID": "donut-stream"}
    picture = backdrop()
    proc = subprocess.Popen([window, "fr" if FRENCH else "en", at("icon.bmp")] + ([picture] if picture else []), env=env,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    lock = threading.Lock()

    def tell(*fields):
        with lock:
            try:
                proc.stdin.write("\t".join(re.sub(r"[\t\r\n]", " ", str(x)) for x in fields) + "\n")
                proc.stdin.flush()
            except (OSError, ValueError):
                pass  # it was closed

    def probe(n, p):
        if p.get("LocalServer") == "yes":
            tell("state", n, "local")
        else:
            threading.Thread(target=lambda: tell("state", n, "ok" if reachable(p) else "bad"), daemon=True).start()

    def show(selected):
        tell("clear")
        for n in profiles():
            p = read_ini(at("profiles", n + ".ini"))
            if is_springfield(p):
                about = say("The community's server, online, with an account there.",
                            "Le serveur de la communauté, en ligne, avec un compte chez eux.")
            elif p.get("LocalServer") == "yes":
                about = say("Your own town on this computer, offline.", "Ta ville sur cet ordinateur, hors ligne.")
            else:
                about = say("A Tapped Out server of your own.", "Un serveur Tapped Out à toi.")
            note = say("This server needs the game built from Project Springfield's APK (4.70.5).",
                       "Ce serveur demande le jeu construit avec l'APK de Project Springfield (4.70.5).") \
                if is_springfield(p) else \
                say("This server needs the game built from EA's own APK (4.69.5); the installed one only talks to Project "
                    "Springfield.", "Ce serveur demande le jeu construit avec l'APK d'EA (4.69.5) ; celui qui est "
                    "installé ne parle qu'à Project Springfield.")
            own = not is_springfield(p) and p.get("LocalServer") != "yes"
            tell("server", n, p.get("Name", n), about, p.get("Server", ""), int(own), int(fits(p, library)), note)
            probe(n, p)
        tell("select", selected if selected in profiles() else current_profile())
    tell("show", int(launcher_settings().get("Launcher", "yes") != "no"))
    show(name)
    chosen = None
    for line in proc.stdout:
        f = line.rstrip("\n").split("\t") + ["", "", ""]
        if f[0] == "play" and f[1] in profiles():
            chosen = f[1]
        elif f[0] == "show":
            extras.set_line(at("launcher.ini"), "Launcher", "yes" if f[1] == "1" else "no")
        elif f[0] == "probe" and f[1] in profiles():
            probe(f[1], read_ini(at("profiles", f[1] + ".ini")))
        elif f[0] == "delete" and f[1] in profiles() and len(profiles()) > 1:
            if read_ini(at("profiles", f[1] + ".ini")).get("Own") == "yes":
                os.remove(at("profiles", f[1] + ".ini"))
            show(name)
        elif f[0] == "save":
            title = f[2].strip()
            try:
                if not title:
                    tell("error", say("Give the server a name.", "Donne un nom au serveur."))
                    continue
                text = extras.server_profile(title, f[3])
            except ValueError:
                tell("error", say("That is not an address. It looks like http://192.168.1.20:9000",
                                  "Ce n'est pas une adresse. Exemple : http://192.168.1.20:9000"))
                continue
            n = f[1]
            if n not in profiles():
                base = re.sub(r"[^a-z0-9]+", "-", title.lower().encode("ascii", "ignore").decode()).strip("-") or "server"
                n = next(x for x in [base] + ["%s-%d" % (base, i) for i in range(2, 1000)]
                         if x not in profiles() and x != "current")
            elif is_springfield(read_ini(at("profiles", n + ".ini"))) or \
                    read_ini(at("profiles", n + ".ini")).get("LocalServer") == "yes":
                continue
            with open(at("profiles", n + ".ini.new"), "w", encoding="utf-8") as out:
                out.write(text)
            os.replace(at("profiles", n + ".ini.new"), at("profiles", n + ".ini"))
            show(n)
    code = proc.wait()
    return name if code not in (0, 1) else chosen  # it could not open: the game starts as it did without it


def update_game():
    """Installs the new version, with a window that shows how far it is. True when it is there."""
    print("updating Donut Stream...", flush=True)
    steps = {"download": say("Downloading the new version", "Téléchargement de la nouvelle version")}
    if FRENCH:  # the installer's steps (setup/install.py)
        steps.update({"Checking this PC and the APK": "Vérification de l'ordinateur et de l'APK",
                      "Getting the tools": "Préparation des outils",
                      "Taking the game out of the APK": "Extraction du jeu depuis l'APK",
                      "Converting the game's code": "Conversion du code du jeu",
                      "Building the game": "Compilation du jeu",
                      "Setting up the server on this PC": "Installation du serveur sur cet ordinateur",
                      "Putting the game together": "Assemblage du jeu"})
    window, proc = at("stable", "launcher"), None
    if os.path.exists(window) and (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
        shutil.copy2(window, window + "-update")  # the installer replaces the first one
        proc = subprocess.Popen([window + "-update", "fr" if FRENCH else "en", at("icon.bmp")] +
                                ([backdrop()] if backdrop() else []), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                text=True, encoding="utf-8")

    def tell(percent, step):
        print("  %3d%% %s" % (percent, steps.get(step, step)), flush=True)
        if proc:
            try:
                proc.stdin.write("progress\t%d\t%s\n" % (percent, steps.get(step, step)))
                proc.stdin.flush()
            except (OSError, ValueError):
                pass  # the window was closed; the work goes on
    try:
        update.install(T, tell)
        return True
    except RuntimeError as e:
        notice(say("Donut Stream was not updated: %s.\nThe version you have still works.",
                   "Donut Stream n'a pas été mis à jour : %s.\nTa version actuelle marche toujours.") % e)
        return False
    finally:
        if proc:
            try:
                proc.stdin.close()
            except OSError:
                pass
            proc.wait()
            os.remove(window + "-update")


def again(a):
    """Starts this script anew, as the update may have changed it."""
    os.environ["DONUT_STREAM_UPDATED"] = "1"
    os.execv(sys.executable, [sys.executable, at("play.py")] + a)


def check(p, name):
    rows = extras.examine(T, p, launcher_settings())
    lines = ["%-8s %s%s" % (state, what, ": " + advice if advice else "") for state, what, advice in rows]
    notice("Server profile: %s\n%s" % (name, "\n".join(lines)))
    return 1 if any(state == "PROBLEM" for state, _, _ in rows) else 0


def share_log(p):
    log = at(p.get("Log") or "_play.log")
    if not os.path.exists(log):
        notice("There is no log yet: %s" % log)
        return 1
    out = at("log-to-share.txt")
    extras.share_log(T, log, out)
    notice("A copy of the last log without sign-in tokens, account ids and your folder's name: %s\n"
           "Look through it before you send it to anyone." % out)
    if not sys.stdout.isatty() and shutil.which("xdg-open"):
        extras.open_folder(T)
    return 0


def main():
    ap = argparse.ArgumentParser(description="Starts The Simpsons: Tapped Out.")
    ap.add_argument("profile", nargs="?", help="a server profile (app/profiles/NAME.ini) for this start only")
    ap.add_argument("--use", metavar="PROFILE", help="play this profile from now on")
    ap.add_argument("--profiles", action="store_true", help="list the server profiles")
    ap.add_argument("--dry-run", action="store_true", help="print the settings and start nothing")
    ap.add_argument("--check", action="store_true", help="look for what is missing on this computer")
    ap.add_argument("--share-log", action="store_true", help="write a copy of the last log without tokens and ids")
    ap.add_argument("--servers", action="store_true", help="show the window with the servers, even when it is turned off")
    towns = ap.add_mutually_exclusive_group()
    towns.add_argument("--backup", action="store_true", help="back up the offline towns now")
    towns.add_argument("--backups", action="store_true", help="list the town backups")
    towns.add_argument("--restore", type=int, metavar="NUMBER", help="bring back a town backup from that list")
    a = ap.parse_args()
    for name in (a.use, a.profile):
        if name and name not in profiles():
            ap.error("no server profile %r; there are: %s" % (name, ", ".join(profiles())))
    if a.use:
        with open(at("profiles", "current.txt"), "w", encoding="ascii") as f:
            f.write(a.use + "\n")
    if a.profiles:
        for name in profiles():
            print("%s %-14s %s" % ("*" if name == current_profile() else " ", name,
                                   read_ini(at("profiles", name + ".ini")).get("Server", "")))
        return 0
    if a.backup or a.backups or a.restore is not None:
        return town_command(a)
    name = a.profile or current_profile()
    p = read_ini(at("profiles", name + ".ini"))
    if a.check:
        return check(p, name)
    if a.share_log:
        return share_log(p)
    work = at(p.get("Work") or "work")
    library = at("lib-shipped", "arm64-v8a", "libscorpio.so")
    if not a.dry_run:
        for path in (at("stable", "arc_boot"), library, work):
            if not os.path.exists(path):
                notice("The game is not complete: %s is missing. Run linux/install.py again." % path)
                return 1
        lock = take_lock()  # held until this script ends
        if not lock:
            notice("The game is already running.")
            return 1
        updated = os.environ.pop("DONUT_STREAM_UPDATED", "") == "1"
        automatic = os.path.exists(at("settings.ini")) and read_ini(at("settings.ini")).get("AutoUpdate") == "yes"
        if automatic and not updated and update.newer(update.look(T, timeout=4), update.installed(T)) and update_game():
            again(sys.argv[1:])
        if a.servers or not (updated or a.profile or a.use or launcher_settings().get("Launcher", "yes") == "no"):
            name = choose_server(name)
            if name is None:
                return 0
            with open(at("profiles", "current.txt"), "w", encoding="ascii") as f:
                f.write(name + "\n")
            p = read_ini(at("profiles", name + ".ini"))
            work = at(p.get("Work") or "work")
            if not os.path.exists(work):
                notice("The game's files for this server are missing: %s. Run linux/install.py again." % work)
                return 1
    if not os.path.exists(at("settings.ini")):
        first_settings()
    settings = read_ini(at("settings.ini"))

    # What the player's own environment says wins over everything here.
    own = {k: v for k, v in os.environ.items() if k.startswith(("ARC_", "SDL_"))}
    env = {"ARC_LIBRARY": library, "ARC_SETTINGS_INI": at("settings.ini"), "ARC_UPDATE_FILE": at("update.ini"),
           "ARC_UPDATE_REQUEST": at("update-request"), "ARC_VERSION": update.installed(T), **profile_env(p, work)}
    env.update(settings_env(settings))
    if not a.dry_run:
        env.update(overlay_env(os.path.join(work, "assets"), settings.get("NoWinter") == "yes"))
    if own.get("ARC_SKIP_TITLE", "0") != "0":
        env.pop("ARC_NO_AUTO_CONTINUE", None)
    env.update(own)
    env.update(game_env(env))
    command = game_command(env, work)
    print("server profile: %s (%s)" % (p.get("Name", name), name))
    if a.dry_run:
        for k in sorted(env):
            print("  %s = %s" % (k, env[k]))
        print(shlex.join(command))
        return 0

    log = at(p.get("Log") or "_play.log")
    if os.path.exists(log):
        os.replace(log, os.path.splitext(log)[0] + "-prev.log")
    launcher = launcher_settings()
    keep_town(launcher)
    watch = update.Watch(T)
    server = start_server(p["Server"]) if p.get("LocalServer") == "yes" else None
    print("starting the game (log: %s)..." % log, flush=True)
    try:
        with open(log, "w", encoding="utf-8") as f:
            if p.get("LocalServer") == "yes":
                f.write("local server dashboard (answers while the game runs): %s/dashboard\n" % p["Server"].rstrip("/"))
                f.flush()
            game = subprocess.Popen(extras.wrapped(command, launcher), cwd=T, env={**os.environ, **env}, stdin=subprocess.DEVNULL, stdout=f,
                                    stderr=subprocess.STDOUT)
            # Ctrl+C or a logout: the game gets it too, and is given the time to save.
            for s in (signal.SIGINT, signal.SIGTERM):
                signal.signal(s, lambda *_: game.poll() is None and game.send_signal(signal.SIGTERM))
            code = game.wait()
    finally:
        stop(server)
        keep_town(launcher)
        wanted = watch.stop()
    print("the game ended (exit %d)" % code)
    if code:
        notice("The game stopped because of a problem (exit %d). The end of its log says what happened: %s" % (code, log))
    if wanted:
        update_game()
        again([name])
    return 0 if code == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
