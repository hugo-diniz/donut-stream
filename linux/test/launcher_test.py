#!/usr/bin/env python3
"""launcher_test.py -- tests play.py's town backups, log cleaning, check and helpers in a made-up app folder."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.dont_write_bytecode = True
import extras  # noqa: E402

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
        for n in ("play.py", "extras.py"):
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


if __name__ == "__main__":
    unittest.main()
