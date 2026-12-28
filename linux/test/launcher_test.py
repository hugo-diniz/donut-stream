#!/usr/bin/env python3
"""launcher_test.py -- tests play.py's town backups, log cleaning, check and helpers in a made-up app folder."""
import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.dont_write_bytecode = True
import extras  # noqa: E402
import play  # noqa: E402
import update  # noqa: E402

GAME = """#!/bin/sh
echo "access_token=abc123secret user@example.com"
[ -n "$GROW" ] && echo more >> towns/mytown
exit ${END:-0}
"""


class Launcher(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.app = os.path.join(self.folder.name, "my app")
        self.write("towns/mytown", "town 1")
        self.write("profiles/server.ini", "Name = Test\nServer = http://127.0.0.1:9\nWork = work\n")
        self.write("settings-default.ini", "NoWinter = no\n")
        self.write("tools/mod_scripts.py", "MODS_VERSION = 1\n")
        self.write("lib-shipped/arm64-v8a/libscorpio.so", "")
        self.write("work/assets/x", "")
        self.write("stable/arc_boot", GAME)
        os.chmod(self.path("stable/arc_boot"), 0o755)
        for n in ("play.py", "extras.py", "update.py"):
            shutil.copy(os.path.join(os.path.dirname(HERE), n), self.app)

    def path(self, name):
        return os.path.join(self.app, name)

    def write(self, name, text):
        os.makedirs(os.path.dirname(self.path(name)), exist_ok=True)
        with open(self.path(name), "w") as f:
            f.write(text)

    def read(self, name):
        with open(self.path(name)) as f:
            return f.read()

    def play(self, *args, **env):
        bare = os.path.join(self.folder.name, "bin")  # no kdialog or zenity: nothing opens on the tester's screen
        if not os.path.isdir(bare):
            os.mkdir(bare)
            os.symlink(shutil.which("sh"), os.path.join(bare, "sh"))
        r = subprocess.run([sys.executable, self.path("play.py"), *args], stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True, env={**os.environ, "PATH": bare, **env}, timeout=30)
        return r.returncode, r.stdout

    def test_backup_only_when_changed(self):
        self.assertTrue(extras.backup(self.app))
        self.assertIsNone(extras.backup(self.app))
        self.write("towns/mytown", "town 2")
        self.assertTrue(extras.backup(self.app))
        self.assertEqual(len(extras.backups(self.app)), 2)

    def test_no_backup_of_an_empty_town(self):
        self.write("towns/mytown", "")
        self.assertIsNone(extras.backup(self.app))

    def test_old_backups_go(self):
        for i in range(6):
            self.write("towns/mytown", "town %d" % i)
            extras.backup(self.app, 3)
        self.assertEqual(len(extras.backups(self.app)), 3)
        self.write("towns/mytown", "lost")
        extras.restore(self.app, extras.backups(self.app)[0])
        self.assertEqual(self.read("towns/mytown"), "town 5")

    def test_restore_keeps_the_replaced_town(self):
        self.play("--backup")
        self.write("towns/mytown", "town 2")
        code, said = self.play("--restore", "1")
        self.assertEqual((code, self.read("towns/mytown")), (0, "town 1"), said)
        self.assertEqual(self.play("--restore", "1")[0], 0)
        self.assertEqual(self.read("towns/mytown"), "town 2")
        self.assertEqual(self.play("--restore", "9")[0], 1)
        self.assertEqual(self.play("--restore", "0")[0], 1)

    def test_damaged_backup_leaves_the_town(self):
        name = extras.backup(self.app)
        with open(self.path("town-backups/" + name), "r+b") as f:
            f.truncate(40)
        code, said = self.play("--restore", "1")
        self.assertEqual((code, self.read("towns/mytown")), (1, "town 1"), said)
        self.assertNotIn("Traceback", said)

    def test_session_backs_up_before_and_after(self):
        code, said = self.play(GROW="1")
        self.assertEqual(code, 0, said)
        self.assertEqual(len(extras.backups(self.app)), 2, said)
        self.write("launcher.ini", "Backups = 0\n")
        self.play(GROW="1")
        self.assertEqual(len(extras.backups(self.app)), 2)

    def test_first_start_is_made_for_a_large_screen(self):
        self.write("settings-default.ini", "# SmoothEdges: off\nSmoothEdges = off\nSharpenPicture = off\n")
        self.play()
        self.assertEqual(self.read("settings.ini"), "# SmoothEdges: off\nSmoothEdges = auto\nSharpenPicture = normal\n")
        self.assertEqual(self.read("window.ini"), "fullscreen = 1\n")
        self.write("settings.ini", "SharpenPicture = off\n")
        self.play()
        self.assertEqual(self.read("settings.ini"), "SharpenPicture = off\n")

    def window(self, script, **env):
        """play.py with a stand-in for the window: a shell script that says SCRIPT and keeps what it was told."""
        self.write("stable/launcher", "#!/bin/sh\n%s\n" % script)
        os.chmod(self.path("stable/launcher"), 0o755)
        return self.play(DISPLAY=":none", **env)

    def test_window_closed_starts_nothing(self):
        code, said = self.window("exit 1")
        self.assertEqual((code, "starting the game" in said), (0, False))

    def test_window_that_cannot_open_starts_the_game(self):
        self.assertIn("starting the game", self.window("exit 3")[1])

    def test_window_turned_off(self):
        self.window("printf 'show\\t0\\n'; exit 1")
        self.assertIn("\nLauncher = no\n", self.read("launcher.ini"))
        self.assertIn("starting the game", self.window("exit 1")[1])

    def test_window_adds_changes_and_plays_a_server(self):
        code, said = self.window("printf 'save\\t\\tChez moi\\t192.168.1.20:9000/\\nplay\\tchez-moi\\n'; exit 0")
        self.assertIn("server profile: Chez moi (chez-moi)", said)
        self.assertEqual(self.read("profiles/current.txt"), "chez-moi\n")
        self.assertIn("Server = http://192.168.1.20:9000\n", self.read("profiles/chez-moi.ini"))
        self.window("printf 'save\\tchez-moi\\tAilleurs\\thttps://example.test\\n'; exit 1")
        self.assertIn("Name = Ailleurs\nServer = https://example.test:443\n", self.read("profiles/chez-moi.ini"))
        self.window("printf 'delete\\tchez-moi\\ndelete\\tserver\\n'; exit 1")
        self.assertEqual((os.path.exists(self.path("profiles/chez-moi.ini")),
                          os.path.exists(self.path("profiles/server.ini"))), (False, True))

    def test_window_refuses_what_is_no_address(self):
        for bad in ("pas une adresse!", "ftp://host", "http://host/path", "http://a:b@host", "http://host:99999", ""):
            with self.assertRaises(ValueError, msg=bad):
                extras.server_address(bad)

    def test_game_failure_is_told(self):
        self.assertEqual(self.play(END="2")[0], 1)

    def test_share_log(self):
        self.play()
        self.assertEqual(self.play("--share-log")[0], 0)
        text = self.read("log-to-share.txt")
        self.assertIn("access_token=<hidden>", text)
        self.assertNotIn("abc123secret", text)
        self.assertNotIn("user@example.com", text)

    def test_redact(self):
        for line, secret in (
                ('Authorization: Bearer QVQxOjEuMDozLjA6NjA', "QVQxOjEuMDozLjA6NjA"),
                ('Authorization: Bearer AT0:2.0:3.0:86400:fakeSECRETfake:12ab', "fakeSECRET"),
                ('sent AT0:2.0:3.0:86400:fakeSECRETfake:12ab to it', "fakeSECRET"),
                ('mh_auth_params: abcdefSECRET', "abcdefSECRET"), ('"userId": "1007012345678"', "1007012345678"),
                ("<UserId>42424242</UserId>", "42424242"), ("GET /mh/games/bg_gameserver_plugin/protoland/38415220190123/",
                                                           "38415220190123"),
                ("x eyJhbGciOiJI.eyJzdWIiOiIx.SflKxwRJSMeKKF2Q y", "eyJzdWIiOiIx"),
                ("/home/marge/games/_play.log", "marge"), ("?email=marge%40example.com&x=1", "marge")):
            self.assertNotIn(secret, extras.redact(line, "/home/marge"), line)
        kept = "[gl] draw check: 836 draws, x0=0x00007ff1bf0df000, frame 12345 at 960x540, sha256 ok"
        self.assertEqual(extras.redact(kept, "/home/marge"), kept)

    def test_check(self):
        rows = {what: state for state, what, _ in extras.examine(self.app, {"Work": "work"}, {"MangoHud": "yes"})}
        self.assertEqual(rows["the game"], "ok")
        os.remove(self.path("stable/arc_boot"))
        code, said = self.play("--check")
        self.assertEqual(code, 1)
        self.assertRegex(said, "PROBLEM +the game: ")

    def test_helpers(self):
        found, extras.shutil.which = extras.shutil.which, lambda n: "/usr/bin/" + n
        try:
            self.assertEqual(extras.wrapped(["game"], {"GameMode": "yes", "MangoHud": "yes"}),
                             ["gamemoderun", "mangohud", "--dlsym", "game"])
            self.assertEqual(extras.wrapped(["game"], {}), ["game"])
            extras.shutil.which = lambda n: None
            self.assertEqual(extras.wrapped(["game"], {"GameMode": "yes", "MangoHud": "yes"}), ["game"])
        finally:
            extras.shutil.which = found

    def test_update(self):
        self.assertTrue(update.newer("1.10.0", "1.9.3") and update.newer("1.0", ""))
        self.assertFalse(update.newer("1.1.0", "1.1.0") or update.newer("<html>", "1.0") or update.newer("", "1.0"))
        self.assertEqual(update.look(self.app, "file:///nowhere"), "")
        self.write("latest", "2.0\n")
        address = "file://" + self.path("latest").replace(" ", "%20")
        self.assertEqual(update.look(self.app, address), "2.0")
        with open(self.path("update.ini")) as f:
            self.assertEqual(f.read(), "Latest = 2.0\n")
        watch = update.Watch(self.app, now=False)
        self.write("update-request", "update")
        self.assertTrue(watch.stop())
        # An installer that only notes how it was called, in a repository like GitHub's archive of it.
        self.write("version.txt", "1.0\n")
        self.write("repo/donut-main/VERSION", "2.0\n")
        self.write("repo/donut-main/linux/install.py", "import sys\nprint('[1/2] Working: 50%')\n"
                   "open(sys.argv[2] + '/called', 'w').write('|'.join(sys.argv[3:]))\n")
        with tarfile.open(self.path("repo.tar.gz"), "w:gz") as t:
            t.add(self.path("repo/donut-main"), "donut-main")
        archive, told = "file://" + self.path("repo.tar.gz").replace(" ", "%20"), []
        with self.assertRaisesRegex(RuntimeError, "install.sh"):
            update.install(self.app, lambda *x: told.append(x), archive)
        self.write("../build/player.apk", "")
        self.write("installed.ini", "Server = springfield\nBuildIn = auto\nDesktop = no\n")
        update.install(self.app, lambda *x: told.append(x), archive)
        self.assertEqual(told, [(0, "download"), (25, "Working")])
        with open(self.path("../called")) as f:
            self.assertEqual(f.read(), "--server|springfield|--build-in|auto|--update|--no-desktop")
        self.write("version.txt", "2.0\n")
        with self.assertRaisesRegex(RuntimeError, "no newer"):
            update.install(self.app, lambda *x: None, archive)

    def test_larger_pictures(self):
        os.makedirs(self.path("content/event"))
        with zipfile.ZipFile(self.path("content/event/big-r1.zip"), "w") as z:
            z.writestr("0", "index")
            z.writestr("1", "pictures")
        with open(self.path("content/event/big-r1.zip"), "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
        fetch = lambda d: play.fetch_larger(self.path("assets"), (("event/big-r2", "event/big-r1", d),),  # noqa: E731
                                            "file://" + self.path("content").replace(" ", "%20") + "/")
        target = self.path("assets/dlc/event/big-r1")
        fetch(digest)  # the game does not have the small one: nothing to replace
        self.assertFalse(os.path.exists(target))
        self.write("assets/dlc/event/big-r2/1", "small")
        fetch("0" * 64)
        self.assertFalse(os.path.exists(target))
        fetch(digest)
        with open(os.path.join(target, "1")) as f:
            self.assertEqual(f.read(), "pictures")


if __name__ == "__main__":
    unittest.main()
