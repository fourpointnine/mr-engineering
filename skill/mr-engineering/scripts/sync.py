#!/usr/bin/env python3
"""Keep a course folder's document cache in step with its documents. Fast and incremental.

Usage: <skill>/.venv/bin/python sync.py <course_dir>      (Windows: <skill>/.venv/Scripts/python.exe)

Cache layout, under <course_dir>/.mr-cache/:
  manifest.json      rel path -> {size, mtime_ns, hash, key}
  text/<key>.txt     extracted text with "=== page N ===" markers and a FIGURE PAGES header
  digests/<key>.md   permanent Haiku-written digest. Its first line is the stamp
                     <!-- mr-digest source="<rel path>" hash="<hash>" -->
  INDEX.md           one entry per document (title, summary, topics), built from the digests

Change detection: a file whose size and mtime are unchanged keeps its stored hash, at the cost of
one stat call. Anything else is re-hashed with BLAKE2b, so a file that was only touched is not
reprocessed. When content changed, the text is re-extracted and the stale digest is deleted.
When a document is gone, its text and digest are removed. When a document was renamed or moved
(same hash), its digest is kept and re-stamped instead of being written again.

Output ends with NEEDS DIGEST lines (path, the text file to read, the file to write, and the
exact stamp line to put first). Dispatch course-reader for those, then run sync again to
rebuild INDEX.md.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

DOC_TYPES = {".pdf", ".md", ".txt"}
FIGURE_HINT = re.compile(r"\b(figure|fig\.|shown|diagram|circuit below|as shown)\b", re.I)
STAMP = re.compile(r'<!-- mr-digest source="(?P<src>[^"]*)" hash="(?P<hash>[0-9a-f]+)" -->')


def file_hash(path: Path) -> str:
    h = hashlib.blake2b(digest_size=12)
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def cache_key(rel: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", rel).strip("_")


def stamp_line(rel: str, digest_hash: str) -> str:
    return f'<!-- mr-digest source="{rel}" hash="{digest_hash}" -->'


def extract_text(doc: Path, out: Path) -> list[int]:
    if doc.suffix.lower() == ".pdf":
        import pypdfium2 as pdfium  # installed into the skill's .venv by install.py

        pdf = pdfium.PdfDocument(str(doc))
        try:
            pages = [pdf[i].get_textpage().get_text_range() for i in range(len(pdf))]
        finally:
            pdf.close()
    else:
        pages = [doc.read_text(encoding="utf-8", errors="replace")]
    figures = [
        n for n, p in enumerate(pages, 1)
        if doc.suffix.lower() == ".pdf" and (FIGURE_HINT.search(p) or len(p.strip()) < 200)
    ]
    head = [f"SOURCE: {doc.name} ({len(pages)} pages)"]
    if figures:
        head.append(f"FIGURE PAGES (diagram not in text, view as image): {figures}")
    body = [f"\n=== page {n} ===\n{p.rstrip()}" for n, p in enumerate(pages, 1)]
    out.write_text("\n".join(head + body) + "\n", encoding="utf-8")
    return figures


def read_stamp(digest: Path) -> tuple[str, str] | None:
    try:
        with digest.open(encoding="utf-8") as f:
            m = STAMP.search(f.readline())
    except OSError:
        return None
    return (m["src"], m["hash"]) if m else None


def build_index(course: Path, digests: Path, manifest: dict) -> int:
    entries = []
    for rel in sorted(manifest):
        d = digests / f"{manifest[rel]['key']}.md"
        if not d.exists():
            continue
        lines = d.read_text(encoding="utf-8").splitlines()
        title = next((l[2:].strip() for l in lines if l.startswith("# ")), rel)
        summary = next((l.split(":", 1)[1].strip() for l in lines if l.lower().startswith("summary:")), "")
        topics = next((l.split(":", 1)[1].strip() for l in lines if l.lower().startswith("topics:")), "")
        entries.append(
            f"## {title}\n- file: `{rel}`  digest: `.mr-cache/digests/{d.name}`\n"
            f"- summary: {summary}\n- topics: {topics}\n"
        )
    text = f"# Course index: {course.name}\n\nBuilt by sync.py from the digests. Do not edit.\n\n"
    (course / ".mr-cache" / "INDEX.md").write_text(text + "\n".join(entries), encoding="utf-8")
    return len(entries)


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    course = Path(sys.argv[1]).expanduser().resolve()
    cache = course / ".mr-cache"
    text_dir, digests = cache / "text", cache / "digests"
    for d in (text_dir, digests):
        d.mkdir(parents=True, exist_ok=True)
    manifest_path = cache / "manifest.json"
    old = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}

    docs = sorted(
        p for p in course.rglob("*")
        if p.is_file() and p.suffix.lower() in DOC_TYPES
        and cache not in p.parents and "notes" not in p.relative_to(course).parts
        and not p.name.startswith(".")
    )
    new: dict[str, dict] = {}
    added, changed, unchanged = [], [], []
    for doc in docs:
        rel = doc.relative_to(course).as_posix()  # the same on Windows, so digests survive a move
        st = doc.stat()
        prev = old.get(rel)
        if prev and prev["size"] == st.st_size and prev["mtime_ns"] == st.st_mtime_ns:
            new[rel] = prev
            unchanged.append(rel)
            continue
        h = file_hash(doc)
        new[rel] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "hash": h, "key": cache_key(rel)}
        if prev and prev["hash"] == h:
            unchanged.append(rel)  # touched but identical
        elif prev:
            changed.append(rel)
        else:
            added.append(rel)

    removed = [rel for rel in old if rel not in new]
    old_by_hash = {old[rel]["hash"]: rel for rel in removed}
    renamed = []
    for rel in list(added):
        src = old_by_hash.get(new[rel]["hash"])
        if src is None:
            continue
        o, n = old[src]["key"], new[rel]["key"]
        for folder, ext in ((text_dir, ".txt"), (digests, ".md")):
            if (folder / f"{o}{ext}").exists():
                (folder / f"{o}{ext}").replace(folder / f"{n}{ext}")
        dg = digests / f"{n}.md"
        if dg.exists():
            lines = dg.read_text(encoding="utf-8").splitlines(keepends=True)
            lines[0] = stamp_line(rel, new[rel]["hash"]) + "\n"
            dg.write_text("".join(lines), encoding="utf-8")
        added.remove(rel)
        removed.remove(src)
        renamed.append(f"{src} -> {rel}")

    for rel in removed:
        key = old[rel]["key"]
        (text_dir / f"{key}.txt").unlink(missing_ok=True)
        (digests / f"{key}.md").unlink(missing_ok=True)
    for rel in changed:
        (digests / f"{new[rel]['key']}.md").unlink(missing_ok=True)

    # Re-extract text when content changed or the text file is missing.
    for rel in new:
        txt = text_dir / f"{new[rel]['key']}.txt"
        if rel in added or rel in changed or not txt.exists():
            extract_text(course / rel, txt)

    # Remove orphans and digests whose stamp does not match the current document.
    keys = {v["key"] for v in new.values()}
    for f in list(text_dir.glob("*.txt")) + list(digests.glob("*.md")):
        if f.stem not in keys:
            f.unlink()
    needs = []
    for rel, meta in new.items():
        dg = digests / f"{meta['key']}.md"
        stamp = read_stamp(dg) if dg.exists() else None
        if stamp != (rel, meta["hash"]):
            dg.unlink(missing_ok=True)
            needs.append(rel)

    manifest_path.write_text(json.dumps(new, indent=1, sort_keys=True), encoding="utf-8")
    indexed = build_index(course, digests, new)

    for label, items in (("added", added), ("changed", changed), ("removed", removed), ("renamed", renamed)):
        for item in items:
            print(f"{label:8} {item}")
    print(f"docs: {len(new)}  unchanged: {len(unchanged)}  indexed: {indexed}  index: {cache / 'INDEX.md'}")
    for rel in needs:
        key = new[rel]["key"]
        print(f"NEEDS DIGEST  {rel}\n  read:  {text_dir / (key + '.txt')}\n  write: {digests / (key + '.md')}"
              f"\n  stamp: {stamp_line(rel, new[rel]['hash'])}")
    if not needs:
        print("all digests current")


if __name__ == "__main__":
    main()
