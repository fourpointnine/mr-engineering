#!/usr/bin/env python3
"""Move a study folder (courses, notes, answers, digests, Claude's memory, the skill) to another PC as one file.

    python package.py export <study folder> [-o FILE]      write the package
    python <package>.pyz [--to FOLDER]                     on the other PC: unpack it and install the skill
    python package.py import <package>.pyz [--to FOLDER]   the same, from an installed skill

<study folder> is the folder that holds the modules. A single module's folder works too.
The package is a zip that Python can run: this file is its __main__.py. Standard library only.

Import checks every checksum before writing anything, skips files that are already identical, and
stops with a list if a different version of a file exists (--overwrite replaces those).
A package holds course documents and personal work, unencrypted. Importing runs the installer inside
it, so only import packages you made yourself.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit, urlunsplit

FORMAT = 1
SKIP_DIRS = {".venv", "__pycache__"}
SKIP_PATHS = {".git", ".claude/worktrees", ".mr-site/server.json", ".mr-site/listener.json"}
OWN_NAME = re.compile(r"mr-engineering-.*\.pyz(\.part)?")
WINDOWS_BAD = re.compile(r'[<>:"|?*\\]|[ .]$')


def claude_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser()


def memory_dir(folder: Path) -> Path:
    """Where Claude Code keeps its memory for sessions started in this folder."""
    return claude_dir() / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(folder)) / "memory"


def checksum(data: bytes) -> str:
    return hashlib.blake2b(data, digest_size=16).hexdigest()


# ---------- export ----------

def walk(folder: Path, skipped: "list[str]"):
    """(relative posix path, file) for everything in the folder that belongs in a package."""
    def fail(error):
        raise error

    for top, dirs, names in os.walk(folder, onerror=fail):
        here = Path(top)
        keep = []
        for d in sorted(dirs):
            rel = (here / d).relative_to(folder).as_posix()
            if d in SKIP_DIRS or rel in SKIP_PATHS or (d == "pages" and here.name == ".mr-cache"):
                continue
            if (here / d).is_symlink():
                skipped.append(f"{rel} (a link to another folder)")
            else:
                keep.append(d)
        dirs[:] = keep
        for n in sorted(names):
            path = here / n
            rel = path.relative_to(folder).as_posix()
            if rel in SKIP_PATHS or n.endswith(".pyc") or (here == folder and OWN_NAME.fullmatch(n)):
                continue
            if path.is_file():
                yield rel, path
            else:
                skipped.append(f"{rel} (a broken link or not a regular file)")


def tool_files() -> "list[tuple[str, Path]]":
    """The skill, agent and installer, from the repo or from an installed copy."""
    skill = Path(__file__).resolve().parent.parent
    repo = skill.parent.parent
    if (repo / "install.py").is_file() and (repo / "agents" / "course-reader.md").is_file():
        install, agent = repo / "install.py", repo / "agents" / "course-reader.md"
    else:
        install, agent = skill / "install.py", claude_dir() / "agents" / "course-reader.md"
    for p in (install, agent):
        if not p.is_file():
            sys.exit(f"Missing {p}. Run `python install.py` from the mr-engineering repo, then try again.")
    files = [("tool/install.py", install), ("tool/agents/course-reader.md", agent)]
    files += [(f"tool/skill/mr-engineering/{rel}", p) for rel, p in walk(skill, []) if rel != "install.py"]
    return files


def clone_git(folder: Path, tmp: Path) -> "Path | None":
    """A clean copy of the folder's history: the current branch only, without passwords in the remote URL."""
    if not (folder / ".git").exists():
        return None

    def git(*args, where=folder, check=True):
        return subprocess.run(["git", "-C", str(where), *args], check=check, capture_output=True, text=True,
                              encoding="utf-8").stdout.strip()

    copy = tmp / "clone"
    try:
        git("clone", "--quiet", "--no-local", "--single-branch", "--no-checkout", str(folder), str(copy))
        git("reset", "--quiet", where=copy)  # fills the index, so git status is right after the import
        url = git("config", "--get", "remote.origin.url", check=False)
        if url:
            parts = urlsplit(url)
            if parts.scheme in ("http", "https"):
                url = urlunsplit(parts._replace(netloc=parts.netloc.rpartition("@")[2]))
            git("remote", "set-url", "origin", url, where=copy)
            git("config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*", where=copy)
        else:
            git("remote", "remove", "origin", where=copy)
        for key in ("user.name", "user.email"):
            value = git("config", "--local", "--get", key, check=False)
            if value:
                git("config", key, value, where=copy)
    except (OSError, subprocess.CalledProcessError) as e:
        print(f"Note: git history left out ({(getattr(e, 'stderr', '') or str(e)).strip()})")
        return None
    return copy / ".git"


def export(folder: Path, out: "Path | None") -> Path:
    folder = folder.expanduser().resolve()
    if not folder.is_dir():
        sys.exit(f"No such folder: {folder}")
    modules = [p for p in sorted(folder.iterdir()) if p.is_dir()]
    if not any((p / mark).exists() for p in [folder, *modules] for mark in (".mr-cache", "notes/boards", ".mr-site")):
        sys.exit(f"{folder} has no mr-engineering courses in it. Give the folder that holds your modules.")
    if out is None:
        now = datetime.now()
        out = folder.parent / f"mr-engineering-{now:%Y-%m-%d}.pyz"
        if out.exists():
            out = folder.parent / f"mr-engineering-{now:%Y-%m-%d-%H%M%S}.pyz"
    out = out.expanduser().resolve()
    if out.exists():
        sys.exit(f"{out} already exists. Choose another name.")

    skipped: "list[str]" = []
    part = out.with_name(out.name + ".part")
    entries: "dict[str, dict]" = {}
    try:
        with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(part, "w") as z:
            os.chmod(part, 0o600)  # personal work: readable by this user only

            def put(name: str, data: bytes) -> None:
                info = zipfile.ZipInfo(name)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                z.writestr(info, data)

            def add(name: str, path: Path) -> None:
                data, st = path.read_bytes(), path.stat()
                put(name, data)
                entries[name] = {"hash": checksum(data), "mtime_ns": st.st_mtime_ns, "mode": st.st_mode & 0o777}

            put("__main__.py", Path(__file__).read_bytes())
            for name, path in tool_files():
                add(name, path)
            for rel, path in walk(folder, skipped):
                if path.resolve() not in (out, part):
                    add(f"files/{rel}", path)
            git = clone_git(folder, Path(tmp))
            if git:
                for rel, path in walk(git, skipped):
                    add(f"files/.git/{rel}", path)
            for sub in [folder, *modules]:
                where = memory_dir(sub)
                if where.is_dir():
                    for rel, path in walk(where, skipped):
                        add(f"memory/{'_' if sub == folder else '_/' + sub.name}/files/{rel}", path)
            put("manifest.json", json.dumps({
                "format": FORMAT, "name": folder.name, "created": datetime.now().isoformat(timespec="seconds"),
                "linked": (claude_dir() / "skills" / "mr-engineering").is_symlink(), "files": entries,
            }).encode("utf-8"))
        part.replace(out)
    finally:
        part.unlink(missing_ok=True)

    size = out.stat().st_size
    courses = [p.name for p in modules if (p / ".mr-cache").exists() or (p / "notes" / "boards").exists()]
    print(f"Wrote {out}  ({size / 1e6:.0f} MB)")
    print(f"  {sum(n.startswith('files/') and not n.startswith('files/.git/') for n in entries)} files"
          f"  modules: {', '.join(courses) or folder.name}"
          f"  memory notes: {sum(n.startswith('memory/') for n in entries)}  git history: {'yes' if git else 'no'}")
    for s in skipped:
        print(f"  NOT INCLUDED  {s}")
    for n in entries:
        if n.startswith("files/") and any(WINDOWS_BAD.search(p) for p in n.split("/")):
            print(f"  NOTE  Windows cannot store this name: {n[6:]}")
    print("Not included: past Claude conversations.")
    print("It is not encrypted and holds course documents and your work: move it privately.")
    if size < 2**32 - 1 and len(entries) < 65000:
        print(f"On the other PC (Python 3.10+):  python {out.name}      (Windows: py {out.name})")
    else:  # Python cannot run a zip this big directly
        print(f"Too big to run directly. Install the skill on the other PC, then:  "
              f"python package.py import {out.name}")
    return out


# ---------- import ----------

def target_of(name: str, dest: Path) -> "Path | None":
    """Where a package entry goes on this PC, or None for the tool. Exits on a name that would leave its folder."""
    parts = PurePosixPath(name).parts
    if name.startswith("/") or any(p == ".." or "\\" in p or (os.name == "nt" and WINDOWS_BAD.search(p))
                                   for p in parts):
        sys.exit(f"This PC cannot store a file with this name: {name}\nNothing was written.")
    if parts[0] == "tool":
        return None
    if parts[0] == "files" and len(parts) > 1:
        base, rest = dest, parts[1:]
    elif parts[0] == "memory" and "files" in parts[2:4]:
        cut = parts.index("files", 2)
        base, rest = memory_dir(dest.joinpath(*parts[2:cut])), parts[cut + 1:]
    else:
        sys.exit(f"Unexpected entry in the package: {name}\nNothing was written.")
    target = base.joinpath(*rest)
    if not target.resolve().is_relative_to(base.resolve()):
        sys.exit(f"{target} is a link to somewhere else.\nNothing was written.")
    return target


def write(target: Path, data: bytes, meta: dict) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".mr-part")
    tmp.write_bytes(data)
    if os.name != "nt":
        tmp.chmod(meta["mode"])
    tmp.replace(target)
    os.utime(target, ns=(meta["mtime_ns"], meta["mtime_ns"]))


def install_tool(z: zipfile.ZipFile, manifest: dict, dest: Path, overwrite: bool) -> bool:
    base = claude_dir()
    skill = base / "skills" / "mr-engineering"
    python = skill / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if python.exists() and (base / "agents" / "course-reader.md").exists() and not overwrite:
        print("The skill is already installed here, so it was left as it is.")
        return True
    with tempfile.TemporaryDirectory() as tmp:
        command = [sys.executable, str(dest / "install.py"), "--link"]
        if not (manifest["linked"] and (dest / "install.py").is_file()):
            for name, meta in manifest["files"].items():
                if name.startswith("tool/"):
                    write(Path(tmp) / name, z.read(name), meta)
            command = [sys.executable, str(Path(tmp) / "tool" / "install.py")]
        return subprocess.run(command).returncode == 0


def import_package(package: Path, to: "Path | None", overwrite: bool, install: bool) -> None:
    package = package.expanduser().resolve()
    try:
        z = zipfile.ZipFile(package)
        manifest = json.loads(z.read("manifest.json"))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as e:
        sys.exit(f"{package} is not a complete mr-engineering package ({e}). Copy it across again.")
    with z:
        if manifest["format"] != FORMAT:
            sys.exit("This package was made by a different version of mr-engineering. Update the skill first.")
        dest = (to.expanduser() if to else Path.cwd() / manifest["name"]).resolve()
        print(f"Package from {manifest['created']}: checking {len(manifest['files'])} files...")
        keep_git = (dest / ".git").exists()
        todo, same, differ = [], 0, []
        for name, meta in manifest["files"].items():
            target = target_of(name, dest)
            try:
                damaged = checksum(z.read(name)) != meta["hash"]
            except (KeyError, zipfile.BadZipFile, zipfile.zlib.error):
                damaged = True
            if damaged:
                sys.exit(f"The package is damaged ({name}). Copy it across again. Nothing was written.")
            if target is None or (keep_git and name.startswith("files/.git/")):
                continue
            if target.is_file():
                if checksum(target.read_bytes()) == meta["hash"]:
                    same += 1
                    continue
                differ.append(target)
            elif target.exists():
                sys.exit(f"{target} is a folder here but a file in the package. Nothing was written.")
            todo.append((name, target, meta))
        if differ and not overwrite:
            print(f"\n{len(differ)} files here differ from the package:")
            for t in differ:
                print(f"  {t}")
            sys.exit("\nNothing was written. Use --to with another folder, or --overwrite to replace "
                     "these files with the package's versions.")
        for name, target, meta in todo:
            write(target, z.read(name), meta)
        print(f"Restored {len(todo)} files to {dest}" + (f" ({same} were already there)" if same else ""))
        if keep_git:
            print("Kept the git history that was already there.")
        if install and not install_tool(z, manifest, dest, overwrite):
            sys.exit("\nYour files are restored, but installing the skill failed (it needs internet access). "
                     "Run the same command again to retry.")
    print(f'\nDone. Restart Claude Code, open it in "{dest}" and type /mr-engineering')


def main() -> None:
    if sys.version_info < (3, 10):
        sys.exit("Python 3.10 or newer is required.")
    package = Path(__file__).parent  # when run as a package, this file is <package>.pyz/__main__.py
    inside = package.is_file()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    if inside:
        im = ap
    else:
        sub = ap.add_subparsers(dest="cmd", required=True)
        ex = sub.add_parser("export", help="write a package")
        ex.add_argument("folder", type=Path)
        ex.add_argument("-o", "--output", type=Path, help="default: mr-engineering-<date>.pyz beside the folder")
        im = sub.add_parser("import", help="unpack a package")
        im.add_argument("package", type=Path)
    im.add_argument("--to", type=Path, metavar="FOLDER", help="default: a folder with the original name, here")
    im.add_argument("--overwrite", action="store_true", help="replace files (and the skill) that differ here")
    im.add_argument("--no-install", action="store_true", help="only restore files, don't install the skill")
    args = ap.parse_args()
    if not inside and args.cmd == "export":
        export(args.folder, args.output)
    else:
        import_package(package if inside else args.package, args.to, args.overwrite, not args.no_install)


if __name__ == "__main__":
    main()
