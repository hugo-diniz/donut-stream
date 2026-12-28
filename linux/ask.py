"""ask.py -- the installer's questions (linux/install.py without an APK, or install.sh): finds the APK and what is
missing on this computer, asks where to play, and answers with the options install.py understands. Nothing is installed
on the system without a yes, and then by the system's own package manager in this terminal."""
import glob
import os
import re
import shutil
import subprocess
import sys

import extras

FRENCH = (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "").startswith("fr")
PAGES = {"springfield": "https://teamtsto.org/"}
# What each part is called by the package managers.
MANAGERS = (
    ("dnf", ["sudo", "dnf", "install"], {"podman": "podman", "ffmpeg": "ffmpeg-free", "SDL2": "sdl2-compat",
                                         "OpenAL": "openal-soft", "cairo": "cairo", "kdialog": "kdialog",
                                         "zenity": "zenity", "gamemode": "gamemode"}),
    ("apt", ["sudo", "apt", "install"], {"podman": "podman", "ffmpeg": "ffmpeg", "SDL2": "libsdl2-2.0-0",
                                         "OpenAL": "libopenal1", "cairo": "libcairo2", "kdialog": "kdialog",
                                         "zenity": "zenity", "venv": "python3-venv", "gamemode": "gamemode"}),
    ("pacman", ["sudo", "pacman", "-S", "--needed"], {"podman": "podman", "ffmpeg": "ffmpeg", "SDL2": "sdl2-compat",
                                                      "OpenAL": "openal", "cairo": "cairo", "kdialog": "kdialog",
                                                      "zenity": "zenity", "gamemode": "gamemode"}),
    ("zypper", ["sudo", "zypper", "install"], {"podman": "podman", "ffmpeg": "ffmpeg", "SDL2": "libSDL2-2_0-0",
                                               "OpenAL": "libopenal1", "cairo": "libcairo2", "kdialog": "kdialog",
                                               "zenity": "zenity", "gamemode": "gamemode"}),
)


def say(english, french):
    return french if FRENCH else english


def ask(question, default=""):
    try:
        return input("%s%s: " % (question, " [%s]" % default if default else "")).strip() or default
    except EOFError:
        print()
        raise KeyboardInterrupt from None


def yes(question, default=True):
    while True:
        a = ask("%s (%s)" % (question, say("Y/n" if default else "y/N", "O/n" if default else "o/N"))).lower()
        if not a:
            return default
        if a[0] in "yo":
            return True
        if a[0] == "n":
            return False


def choose(question, options, default=1):
    print("\n" + question)
    for i, text in enumerate(options, 1):
        print("  %d. %s" % (i, text))
    while True:
        a = ask(say("Your choice", "Ton choix"), str(default))
        if a.isdigit() and 1 <= int(a) <= len(options):
            return int(a) - 1


def missing(server):
    """What this computer still needs, by the names in MANAGERS."""
    out = []
    if not (shutil.which("podman") or shutil.which("docker") or
            all(shutil.which(t) for t in ("clang", "clang++", "ld.lld", "pkg-config"))):
        out.append("podman")
    if not shutil.which("ffmpeg"):
        out.append("ffmpeg")
    libraries = subprocess.run([shutil.which("ldconfig") or "/sbin/ldconfig", "-p"], capture_output=True, text=True).stdout
    for name, file in (("SDL2", "libSDL2-2.0.so.0"), ("OpenAL", "libopenal.so.1"), ("cairo", "libcairo.so.2")):
        if libraries and file not in libraries:
            out.append(name)
    if not (shutil.which("kdialog") or shutil.which("zenity")):
        out.append("kdialog" if "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "") else "zenity")
    if subprocess.run([sys.executable, "-c", "import ensurepip, venv"], capture_output=True).returncode:
        out.append("venv")
    return out


def add_missing(server):
    names = missing(server)
    if not names:
        print(say("This computer has everything the game needs.", "Cet ordinateur a tout ce qu'il faut."))
        return
    manager = next((m for m in MANAGERS if shutil.which(m[0])), None)
    print(say("Missing on this computer: ", "Il manque sur cet ordinateur : ") + ", ".join(names))
    if not manager:
        print(say("Install them with your system's package manager, then start this again.",
                  "Installe-les avec le gestionnaire de paquets de ton système, puis relance ceci."))
        raise KeyboardInterrupt
    command = manager[1] + [manager[2].get(n, n) for n in names]
    print("  " + " ".join(command))
    if yes(say("Run this command now? It asks for your password.", "Lancer cette commande ? Elle demandera ton mot de passe.")):
        subprocess.run(command)
    left = [n for n in missing(server) if n in ("podman", "venv")]
    if left:
        print(say("Still missing, and the game cannot be built without: ",
                  "Il manque encore, et le jeu ne peut pas être construit sans : ") + ", ".join(left))
        raise KeyboardInterrupt


def right_apk(source, path, vanilla):
    r = subprocess.run([sys.executable, os.path.join(source, "setup", "from_apk.py"), path, "--check"]
                       + (["--vanilla"] if vanilla else []), capture_output=True, text=True)
    return r.returncode == 0


def downloads():
    folder = ""
    if shutil.which("xdg-user-dir"):
        folder = subprocess.run(["xdg-user-dir", "DOWNLOAD"], capture_output=True, text=True).stdout.strip()
    return [f for f in dict.fromkeys((folder, os.path.expanduser("~/Downloads"), os.path.expanduser("~/Téléchargements"),
                                      os.getcwd())) if f and os.path.isdir(f)]


def find_apk(source, vanilla):
    which = say("EA's own APK, version 4.69.5", "l'APK d'EA, version 4.69.5") if vanilla else \
        say("Project Springfield's APK (Springfield-V08.apk, 4.70.5)", "l'APK de Project Springfield (Springfield-V08.apk, 4.70.5)")
    for folder in downloads():
        for path in sorted(glob.glob(os.path.join(glob.escape(folder), "*.apk")), key=os.path.getmtime, reverse=True):
            if os.path.getsize(path) > 30 << 20 and right_apk(source, path, vanilla):
                if yes(say("Found %s. Use it?", "Trouvé : %s. L'utiliser ?") % path):
                    return path
    print(say("The game's own file is needed: %s." % which, "Il faut le fichier du jeu : %s." % which))
    if not vanilla:
        print(say("It is on Project Springfield's site, under Downloads: ", "Il est sur le site de Project Springfield, page Downloads : ")
              + PAGES["springfield"])
    while True:
        path = ask(say("Path of the APK (you can drop the file here)", "Chemin de l'APK (tu peux glisser le fichier ici)"))
        path = os.path.expanduser(re.sub(r"^file://", "", path.strip().strip("'\"").replace("\\ ", " ")))
        if not os.path.isfile(path):
            print(say("There is no such file.", "Ce fichier n'existe pas."))
        elif right_apk(source, path, vanilla):
            return path
        else:
            print(say("That is not the right version of the game.", "Ce n'est pas la bonne version du jeu."))


def questions(source, default_dest):
    """install.py's arguments, and what to do once it is done: (arguments, settings for launcher.ini, picture, play)."""
    print("Donut Stream\n" + say("A few questions, then the game installs itself. Ctrl+C stops at any time.",
                                 "Quelques questions, puis le jeu s'installe tout seul. Ctrl+C arrête à tout moment."))
    where = choose(say("Where do you want to play?", "Où veux-tu jouer ?"), (
        say("Online, on Project Springfield (the community's server)", "En ligne, sur Project Springfield (le serveur de la communauté)"),
        say("Offline, on this computer (3.4 GB more to download)", "Hors ligne, sur cet ordinateur (3,4 Go de plus à télécharger)"),
        say("On a server I already run", "Sur un serveur que je fais déjà tourner")))
    server = ("springfield", "local", "")[where]
    while not server:
        try:
            server = extras.server_address(ask(say("Its address", "Son adresse"), "http://192.168.1.20:9000"))[0]
        except ValueError:
            print(say("That is not an address.", "Ce n'est pas une adresse."))
    print()
    add_missing(server)
    apk = find_apk(source, server != "springfield")
    dest = os.path.abspath(os.path.expanduser(ask(say("\nFolder for the game", "\nDossier du jeu"), default_dest)))
    args = [apk, dest, "--server", server]
    if server == "local":
        town = ask(say("A town file to start from (Enter: a new town)", "Un fichier de ville à reprendre (Entrée : nouvelle ville)"))
        if town:
            args += ["--town", os.path.expanduser(town)]
    if not yes(say("Add the game to your desktop's menu?", "Ajouter le jeu au menu du bureau ?")):
        args.append("--no-desktop")
    settings = {}
    if shutil.which("gamemoderun") and yes(say("Use GameMode while playing (full processor speed)?",
                                               "Utiliser GameMode pendant le jeu (processeur à pleine vitesse) ?")):
        settings["GameMode"] = "yes"
    picture = os.path.expanduser(ask(say("A picture for the launcher's background (Enter: none)",
                                         "Une image de fond pour le lanceur (Entrée : aucune)")).strip("'\""))
    if picture and not (os.path.isfile(picture) and picture.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))):
        print(say("That is no JPEG, PNG or WebP picture: left out.", "Ce n'est pas une image JPEG, PNG ou WebP : ignorée."))
        picture = ""
    print(say("\nServer: %s\nAPK:    %s\nFolder: %s", "\nServeur : %s\nAPK :     %s\nDossier : %s") % (server, apk, dest))
    print(say("The first time takes about 10 to 30 minutes, most of it compiling.",
              "La première fois prend environ 10 à 30 minutes, surtout de la compilation."))
    if not yes(say("Install?", "Installer ?")):
        raise KeyboardInterrupt
    return args, settings, picture


def finish(dest, settings, picture):
    """The answers that belong to the installed game, and the offer to start it."""
    app = os.path.join(dest, "app")
    ini = os.path.join(app, "launcher.ini")
    if settings and not os.path.exists(ini):
        with open(ini, "w", encoding="utf-8") as f:
            f.write(extras.LAUNCHER_INI)
    for key, value in settings.items():
        extras.set_line(ini, key, value)
    if picture:
        kind = os.path.splitext(picture)[1].lower()
        for old in ("png", "jpg", "jpeg", "webp"):
            if os.path.exists(os.path.join(app, "background." + old)):
                os.remove(os.path.join(app, "background." + old))
        shutil.copyfile(picture, os.path.join(app, "background" + kind))
    if yes(say("Start the game now?", "Lancer le jeu maintenant ?")):
        subprocess.Popen([os.path.join(dest, "donut-stream")], start_new_session=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
