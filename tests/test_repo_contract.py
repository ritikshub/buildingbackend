"""Tests for the executable repo contract.

Two layers:
1. The real repo must pass every whole-repo check.
2. Each check must actually FAIL when its rule is broken -- a lint that never
   fires is just prose with extra steps.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("check_contract", REPO / "scripts" / "check_contract.py")
contract = importlib.util.module_from_spec(spec)
assert spec.loader
spec.loader.exec_module(contract)


CHECKS = [
    contract.check_fence_tags,
    contract.check_diagrams,
    contract.check_palette,
    contract.check_generated,
    contract.check_readme_links,
    contract.check_stdlib_only,
]


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__)
def test_repo_passes_check(check):
    result = check()
    assert result["ok"], f"{check.__name__}: {result['violations'][:10]}"


def test_script_exits_zero():
    proc = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "check_contract.py"), "--json"],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_build_parses_cleanly():
    proc = subprocess.run(["node", str(REPO / "site" / "build.js")], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "Stats" in proc.stdout or "lessons" in proc.stdout.lower()


# ---- negative tests: prove the checks bite ----

def test_fences_detects_missing_tag():
    fences = contract.fences("text\n```\ncode\n```\n")
    assert fences == [(2, "", "code")]


def test_fences_detects_unclosed_block():
    assert contract.fences("```python\nprint(1)\n") == [(1, "python", "print(1)")]


@pytest.mark.parametrize(
    "body, expected",
    [
        ('<svg><text fill="currentColor">ok</text></svg>', None),
        ('<svg><text fill="red">bad</text></svg>', "currentColor"),
        ('<svg><filter id="blur"/></svg>', "filter"),
        ('<svg><marker id="a"/><marker id="a"/></svg>', "duplicate"),
    ],
)
def test_diagram_check_bites(tmp_path, monkeypatch, body, expected):
    (tmp_path / "phases").mkdir()
    (tmp_path / "phases" / "lesson").mkdir()
    (tmp_path / "phases" / "lesson" / "docs").mkdir()
    (tmp_path / "phases" / "lesson" / "docs" / "en.md").write_text(
        "# T\n\n> A sufficiently long summary line for the lesson.\n\n```svg\n" + body + "\n```\n"
    )
    monkeypatch.setattr(contract, "REPO", tmp_path)
    monkeypatch.setattr(contract, "tracked", lambda pattern="": ["phases/lesson/docs/en.md"])
    result = contract.check_diagrams()
    if expected is None:
        assert result["ok"], result["violations"]
    else:
        assert not result["ok"]
        assert any(expected in line for line in result["violations"])


def test_palette_check_bites(tmp_path, monkeypatch):
    (tmp_path / "site").mkdir()
    (tmp_path / "site" / "style.css").write_text("a { color: #ff0000; }\n")
    monkeypatch.setattr(contract, "REPO", tmp_path)
    monkeypatch.setattr(contract, "tracked", lambda pattern="": ["site/style.css"])
    result = contract.check_palette()
    assert not result["ok"]
    assert any("colour literal" in line for line in result["violations"])


def test_mobile_scroll_check_bites(tmp_path, monkeypatch):
    (tmp_path / "site").mkdir()
    (tmp_path / "site" / "style.css").write_text("pre { white-space: pre; }\n")
    monkeypatch.setattr(contract, "REPO", tmp_path)
    result = contract.check_mobile_code_scroll()
    assert not result["ok"]
    assert any("overflow-x" in line for line in result["violations"])


def test_stdlib_check_bites(tmp_path, monkeypatch):
    (tmp_path / "phases" / "01-a" / "01-b" / "code").mkdir(parents=True)
    bad = tmp_path / "phases" / "01-a" / "01-b" / "code" / "main.py"
    bad.write_text("import httpx\n")
    monkeypatch.setattr(contract, "REPO", tmp_path)
    monkeypatch.setattr(contract, "tracked", lambda pattern="": [str(bad.relative_to(tmp_path))])
    result = contract.check_stdlib_only()
    assert not result["ok"]
    assert any("httpx" in line for line in result["violations"])


def test_roadmap_rows_are_found_by_phase_and_number():
    rows = contract.roadmap_rows(
        "## Phase 3: APIs\n| 01 | REST | x |\n## Notes\n| 02 | not a lesson |\n"
    )
    assert rows == {(3, 1)}


def test_every_lesson_has_a_roadmap_row():
    rows = contract.roadmap_rows(contract.read("ROADMAP.md"))
    missing = [d.name for d in contract.lesson_dirs()
               if (int(d.parent.name[:2]), int(d.name[:2])) not in rows]
    assert not missing
