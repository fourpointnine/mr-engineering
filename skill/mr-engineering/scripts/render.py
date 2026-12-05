#!/usr/bin/env python3
"""Render one page of a course PDF to PNG, so a reader agent can look at a figure.

Usage: <skill>/.venv/bin/python render.py <course_dir> <pdf path relative to course_dir> <page>

Writes <course_dir>/.mr-cache/pages/<cache key>-p<page>.png and prints its path. The name is
unique per document and page, so parallel readers never see each other's pages. An existing
render is reused.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sync import cache_key  # noqa: E402  (same key scheme as the text and digest caches)


def main() -> None:
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    course = Path(sys.argv[1]).expanduser().resolve()
    rel, page = sys.argv[2], int(sys.argv[3])
    out = course / ".mr-cache" / "pages" / f"{cache_key(rel)}-p{page}.png"
    if not out.exists():
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(str(course / rel))
        try:
            if not 1 <= page <= len(pdf):
                sys.exit(f"page {page} out of range: {rel} has {len(pdf)} pages")
            out.parent.mkdir(parents=True, exist_ok=True)
            pdf[page - 1].render(scale=110 / 72).to_pil().save(out)
        finally:
            pdf.close()
    print(out)


if __name__ == "__main__":
    main()
