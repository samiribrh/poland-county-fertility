"""Build the Moodle submission zip: source code only, no data.

Usage:
    python scripts/make_zip.py Surname Firstname StudentNumber
→ Surname_Firstname_StudentNumber_Project.zip in the project root.

The course rules: a single .zip, ONLY source code (.py/.ipynb...), README.md,
requirements.txt; NO datasets or database files.
"""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOWED_EXT: set[str] = {".py", ".ipynb", ".sql", ".md", ".txt", ".example"}
EXCLUDED_DIRS: set[str] = {"data", "figures", "docs", ".venv", ".git", "__pycache__",
                           ".pytest_cache", ".ipynb_checkpoints", ".superpowers"}


def _ascii(text: str) -> str:
    """'Wójcik-Łęcka' → 'Wojcik-Lecka'; spaces become hyphens."""
    text = text.replace("Ł", "L").replace("ł", "l")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", "-", text.strip())


def zip_name(surname: str, firstname: str, student_number: str) -> str:
    """Course naming convention: Surname_Firstname_StudentNumber_Project.zip (Latin letters only)."""
    if not student_number.isdigit():
        raise ValueError(f"Student number must be digits only, got {student_number!r}")
    return f"{_ascii(surname)}_{_ascii(firstname)}_{student_number}_Project.zip"


def build_zip(root: Path, out: Path, allowed_ext: set[str]) -> list[str]:
    """Zip every allowed file under ``root``; return the archive paths that were included."""
    root, out = Path(root), Path(out)
    included = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path == out:
            continue
        rel = path.relative_to(root)
        if any(part in EXCLUDED_DIRS for part in rel.parts[:-1]):
            continue
        if path.name == ".env" or path.suffix not in allowed_ext:
            continue
        included.append(rel.as_posix())
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in included:
            zf.write(root / rel, rel)
    return included


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("surname")
    parser.add_argument("firstname")
    parser.add_argument("student_number")
    args = parser.parse_args()
    out = ROOT / zip_name(args.surname, args.firstname, args.student_number)
    files = build_zip(ROOT, out, ALLOWED_EXT)
    print(f"{out.name}: {len(files)} files, {out.stat().st_size / 1024:.0f} KB")
    for f in files:
        print("  ", f)


if __name__ == "__main__":
    sys.exit(main())
