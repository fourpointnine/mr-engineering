#!/usr/bin/env python3
"""Install, update or remove the mr-engineering skill for Claude Code. Works on Windows, macOS and Linux.

    python install.py              install, or update after a `git pull`
    python install.py --link       link to this repo instead of copying (for editing the skill)
    python install.py --uninstall  remove the skill, the agent and the skill's Python environment

What it does:
  1. Puts the skill in  <claude dir>/skills/mr-engineering/
  2. Puts the agent in  <claude dir>/agents/course-reader.md
  3. Creates  <claude dir>/skills/mr-engineering/.venv  with SymPy, NumPy, SciPy, Matplotlib, Schemdraw and
     pypdfium2. These are only used by the skill and don't touch your system Python.
<claude dir> is ~/.claude, or $CLAUDE_CONFIG_DIR if you set it.
"""
import argparse
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

REPO = Path(__file__).resolve().parent
SKILL_SRC = REPO / "skill" / "mr-engineering"
AGENT_SRC = REPO / "agents" / "course-reader.md"
IGNORE = shutil.ignore_patterns(".venv", "__pycache__", "*.pyc")


def claude_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser()


def venv_python(skill_dir: Path) -> Path:
    sub = ("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")
    return skill_dir / ".venv" / sub[0] / sub[1]


def remove(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def place(src: Path, dest: Path, link: bool) -> str:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if link:
        if dest.is_symlink() and dest.resolve() == src:
            return "already linked"
        keep_venv = dest / ".venv" if src.is_dir() and not dest.is_symlink() else None
        if keep_venv and keep_venv.exists():
            shutil.rmtree(keep_venv)  # the linked copy gets its own .venv inside the repo
        remove(dest)
        try:
            dest.symlink_to(src, target_is_directory=src.is_dir())
            return "linked"
        except OSError:
            print("  could not create a symlink (on Windows, enable Developer Mode); copying instead")
    if dest.is_symlink():
        dest.unlink()
    if src.is_dir():
        shutil.copytree(src, dest, ignore=IGNORE, dirs_exist_ok=True)  # keeps an existing .venv
    else:
        shutil.copy2(src, dest)
    return "copied"


def make_venv(skill_dir: Path) -> None:
    py = venv_python(skill_dir)
    if not py.exists():
        print("  creating the Python environment (one-off)...")
        venv.EnvBuilder(with_pip=True).create(skill_dir / ".venv")
    print("  installing maths and PDF packages (first time takes a minute or two)...")
    subprocess.run(
        [str(py), "-m", "pip", "install", "--quiet", "--upgrade", "-r", str(skill_dir / "requirements.txt")],
        check=True,
    )
    subprocess.run(
        [str(py), "-c", "import sympy, numpy, scipy, matplotlib, schemdraw, pypdfium2"], check=True
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--link", action="store_true", help="symlink to this repo instead of copying")
    ap.add_argument("--uninstall", action="store_true", help="remove the skill and agent")
    args = ap.parse_args()
    if sys.version_info < (3, 10):
        sys.exit("Python 3.10 or newer is required.")

    base = claude_dir()
    skill_dest = base / "skills" / "mr-engineering"
    agent_dest = base / "agents" / "course-reader.md"

    if args.uninstall:
        for p in (skill_dest, agent_dest):
            remove(p)
        print(f"Removed {skill_dest} and {agent_dest}.")
        print("Your course folders (PDFs, notes, .mr-cache) were not touched.")
        return

    print(f"Installing into {base}")
    print(f"  skill: {place(SKILL_SRC, skill_dest, args.link)}  -> {skill_dest}")
    print(f"  agent: {place(AGENT_SRC, agent_dest, args.link)}  -> {agent_dest}")
    if not skill_dest.is_symlink():
        shutil.copy2(REPO / "install.py", skill_dest / "install.py")  # so package.py can put it in a package
    make_venv(skill_dest)
    print("\nDone. Restart Claude Code, open it in a folder with your course documents and type /mr-engineering")


if __name__ == "__main__":
    main()
