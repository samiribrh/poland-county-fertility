"""Tests for the Moodle zip builder: code only, never data."""

import re
import zipfile

import pytest

from scripts.make_zip import ALLOWED_EXT, build_zip, zip_name


def make_tree(root):
    files = {
        "app.py": "print('app')",
        "README.md": "# readme",
        "requirements.txt": "pandas",
        ".env.example": "BDL_API_KEY=",
        "src/a.py": "x = 1",
        "sql/queries/q.sql": "SELECT 1;",
        "notebooks/eda.ipynb": "{}",
        "tests/test_a.py": "def test(): pass",
        "data/project.db": "binary",
        "data/raw/x.json": "{}",
        "figures/x.png": "png",
        "docs/d.md": "design",
        ".env": "BDL_API_KEY=secret",
        ".venv/lib/site.py": "venv",
        "src/__pycache__/a.cpython-312.pyc": "pyc",
    }
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def test_zip_contains_code_only(tmp_path):
    make_tree(tmp_path)
    out = tmp_path / "out.zip"
    included = build_zip(tmp_path, out, ALLOWED_EXT)
    names = set(zipfile.ZipFile(out).namelist())
    assert names == set(included)
    assert {"app.py", "README.md", "requirements.txt", ".env.example", "src/a.py",
            "sql/queries/q.sql", "notebooks/eda.ipynb", "tests/test_a.py"} <= names
    for forbidden in ("data/", "figures/", "docs/", ".venv/", "__pycache__"):
        assert not any(n.startswith(forbidden) or forbidden in n.split("/") or n == forbidden for n in names), forbidden
    assert ".env" not in names


def test_zip_name_format():
    name = zip_name("Kowalski", "Jan", "123456")
    assert name == "Kowalski_Jan_123456_Project.zip"
    assert re.fullmatch(r"[A-Za-z]+_[A-Za-z]+_\d+_Project\.zip", name)


def test_zip_name_strips_polish_letters_and_spaces():
    assert zip_name("Wójcik-Łęcka", "Zoë Anna", "42") == "Wojcik-Lecka_Zoe-Anna_42_Project.zip"


def test_zip_name_rejects_non_numeric_student_number():
    with pytest.raises(ValueError):
        zip_name("Kowalski", "Jan", "12a")


def test_hidden_tool_directories_are_excluded(tmp_path):
    (tmp_path / ".tooling").mkdir()
    (tmp_path / ".tooling" / "notes.md").write_text("x")
    (tmp_path / "app.py").write_text("x")
    names = build_zip(tmp_path, tmp_path / "o.zip", ALLOWED_EXT)
    assert names == ["app.py"]


def test_real_project_zip_contains_every_source_file(tmp_path):
    from scripts.make_zip import ROOT

    names = set(build_zip(ROOT, tmp_path / "project.zip", ALLOWED_EXT))
    expected = {p.relative_to(ROOT).as_posix() for pattern in ("src/*.py", "sql/*.sql", "sql/queries/*.sql",
                                                               "scripts/*.py", "notebooks/*.ipynb")
                for p in ROOT.glob(pattern)}
    assert expected <= names
    assert {"app.py", "README.md", "requirements.txt", "pyproject.toml"} <= names
    assert not any(n.startswith(("data/", "figures/")) or n.endswith((".db", ".png", ".json")) for n in names)
