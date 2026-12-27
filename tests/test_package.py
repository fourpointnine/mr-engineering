"""Tests for skill/mr-engineering/scripts/package.py: python3 -m unittest discover -s tests"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "skill" / "mr-engineering" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import package  # noqa: E402


class Package(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        self.site = self.dir / "old pc" / "studies"
        self.out = self.dir / "p.pyz"
        for rel, text in {
            "abc1/lectures/L1 ünit.txt": "ohm", "abc1/notes/_progress.md": "progress",
            "abc1/notes/boards/b.answers.json": "{}", "abc1/.mr-cache/digests/d.md": "digest",
            "abc1/.mr-cache/keys/k.md": "key", "abc1/.mr-cache/pages/p.png": "x",
            ".mr-site/here.json": "{}", ".mr-site/server.json": "{}", ".mr-site/listener.json": "{}",
            ".claude/settings.json": "{}", ".claude/worktrees/w/f": "x", "t/.venv/f": "x",
            "mr-engineering-2026-01-01.pyz": "x",
        }.items():
            self.put(self.site / rel, text)
        self.put(self.memory("a", self.site) / "MEMORY.md", "index")
        self.put(self.memory("a", self.site / "abc1") / "m.md", "module")

    def put(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def env(self, pc):
        return {**os.environ, "CLAUDE_CONFIG_DIR": str(self.dir / pc)}

    def memory(self, pc, folder):
        slug = "".join(c if c.isascii() and c.isalnum() else "-" for c in str(folder))
        return self.dir / pc / "projects" / slug / "memory"

    def run_py(self, pc, *args):
        return subprocess.run([sys.executable, *map(str, args)], env=self.env(pc), capture_output=True,
                              text=True, cwd=self.dir)

    def export(self):
        r = self.run_py("a", SCRIPTS / "package.py", "export", self.site, "-o", self.out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def load(self, *args):
        return self.run_py("b", self.out, "--no-install", *args)

    def test_round_trip(self):
        doc = self.site / "abc1/lectures/L1 ünit.txt"
        os.utime(doc, ns=(1_600_000_000_123_456_700, 1_600_000_000_123_456_700))
        self.export()
        r = self.load()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        dest = self.dir / "studies"
        got = {p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()}
        self.assertEqual(got, {
            "abc1/lectures/L1 ünit.txt", "abc1/notes/_progress.md", "abc1/notes/boards/b.answers.json",
            "abc1/.mr-cache/digests/d.md", "abc1/.mr-cache/keys/k.md", ".mr-site/here.json", ".claude/settings.json"})
        self.assertEqual((dest / "abc1/lectures/L1 ünit.txt").stat().st_mtime_ns, doc.stat().st_mtime_ns)
        self.assertEqual((self.memory("b", dest) / "MEMORY.md").read_text(), "index")
        self.assertEqual((self.memory("b", dest / "abc1") / "m.md").read_text(), "module")
        with zipfile.ZipFile(self.out) as z:
            self.assertIn("tool/install.py", z.namelist())
            self.assertIn("tool/skill/mr-engineering/SKILL.md", z.namelist())
            self.assertIn("tool/agents/course-reader.md", z.namelist())
        self.assertEqual(self.load().returncode, 0)  # running it again changes nothing

    def test_conflict_writes_nothing_until_overwrite(self):
        self.export()
        dest = self.dir / "new"
        self.put(dest / "abc1/notes/_progress.md", "newer")
        r = self.load("--to", dest)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("_progress.md", r.stdout)
        self.assertEqual([p for p in dest.rglob("*") if p.is_file()], [dest / "abc1/notes/_progress.md"])
        self.assertFalse((self.dir / "b").exists())
        self.assertEqual(self.load("--to", dest, "--overwrite").returncode, 0)
        self.assertEqual((dest / "abc1/notes/_progress.md").read_text(), "progress")

    def test_damaged_package_writes_nothing(self):
        self.export()
        bad = self.dir / "bad.pyz"
        with zipfile.ZipFile(self.out) as a, zipfile.ZipFile(bad, "w") as b:
            for n in a.namelist():
                b.writestr(n, b"changed" if n.endswith("_progress.md") else a.read(n))
        r = self.run_py("b", bad, "--no-install")
        self.assertIn("damaged", r.stderr)
        self.assertFalse((self.dir / "studies").exists())

    def test_unsafe_names_are_refused(self):
        for name in ("files/../../x", "/etc/x", "files/a\\..\\x", "other/x"):
            with self.subTest(name), self.assertRaises(SystemExit):
                package.target_of(name, self.dir)

    def test_refuses_a_folder_without_courses(self):
        (self.dir / "empty").mkdir()
        r = self.run_py("a", SCRIPTS / "package.py", "export", self.dir / "empty")
        self.assertNotEqual(r.returncode, 0)

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_git_history_is_clean(self):
        def git(where, *args):
            return subprocess.run(["git", "-C", str(where), "-c", "user.name=t", "-c", "user.email=t@example.com",
                                   *args], check=True, capture_output=True, text=True).stdout.strip()
        git(self.site, "init", "-q", "-b", "main")
        self.put(self.site / "tracked.txt", "one")
        git(self.site, "add", "tracked.txt")
        git(self.site, "commit", "-qm", "first")
        git(self.site, "branch", "private")
        git(self.site, "remote", "add", "origin", "https://me:secret@example.com/r.git")
        self.put(self.site / "tracked.txt", "uncommitted")
        self.export()
        self.assertEqual(self.load().returncode, 0)
        dest = self.dir / "studies"
        self.assertEqual(git(dest, "log", "--format=%s"), "first")
        self.assertEqual(git(dest, "branch", "--format=%(refname:short)"), "main")
        self.assertEqual(git(dest, "remote", "get-url", "origin"), "https://example.com/r.git")
        self.assertEqual(git(dest, "diff", "--name-only"), "tracked.txt")


if __name__ == "__main__":
    unittest.main()
