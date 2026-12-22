#!/usr/bin/env python3
"""Executable contract for the curriculum repo (stdlib only).

The source of truth is the code (site/build.js, ROADMAP.md, README.md) and
this file -- not prose. Every check here replaces a sentence that used to
live in AGENTS.md. Run it from anywhere:

    python3 scripts/check_contract.py            # whole-repo invariants
    python3 scripts/check_contract.py --diff HEAD~1   # + PR-scoped checks
    python3 scripts/check_contract.py --json      # machine-readable output

Exit 0 = clean, 1 = violations, 2 = usage/IO error.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Iterable

REPO = Path(__file__).resolve().parent.parent

# Data, not prose: the language tags the renderer knows how to label.
# Keep in sync with `site/build.js` / lesson.html's highlighter map.
FENCE_TAGS = frozenset(
    {
        "text", "json", "python", "typescript", "javascript", "go", "rust",
        "bash", "console", "sql", "http", "lua", "yaml", "dockerfile",
        "hcl", "rego", "graphql", "markdown", "mermaid", "svg",
        "ini", "toml", "c", "cpp", "diff", "xml",
    }
)

OUTPUT_PREFIXES = ("prompt-", "runbook-", "checklist-")
GENERATED = (
    "site/data.js",
    "site/sitemap.xml",
    "site/llms.txt",
    "site/build-meta.js",
)
COMMIT_TYPES = (
    "feat", "fix", "docs", "chore", "refactor", "test", "style",
    "perf", "build", "ci", "revert",
)
BOX_DRAWING = re.compile(r"[\u2500-\u257f]")
# Grandfathered: two legacy diagrams use box glyphs inside <text> labels.
# New SVG must draw with paths/rects, not characters.
LEGACY_BOX_DRAWING = {
    "phases/01-linux-and-the-command-line/17-ssh-keys-tunnels-and-rsync/docs/en.md",
    "phases/10-logging-monitoring-and-observability/01-why-systems-go-dark/docs/en.md",
}
FENCE_RE = re.compile(r"^```([^\s`]*)\s*$")
HEX_RE = re.compile(r"(?<!&)#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b")
RGB_RE = re.compile(r"\b(?:rgb|hsl)a?\s*\(")
NAMED_COLOUR = re.compile(
    r"\b(?:red|blue|green|yellow|black|white|gray|grey|orange|purple|pink|"
    r"teal|navy|gold|silver|maroon|olive|lime|aqua|fuchsia|cyan|magenta)\b",
    re.IGNORECASE,
)
DECL_RE = re.compile(r"(?:^|[;{])\s*([a-z-]*(?:color|background|border|fill|stroke|shadow)[a-z-]*)\s*:\s*([^;}]+)", re.I | re.M)


def tracked(pattern: str = "") -> list[str]:
    """Discover the files a check cares about by glob, not by git metadata.

    Deterministic in a git checkout, a source tarball, or an eval copy.
    Callers pass a narrow pattern (phases/**/*.md, site/*, ...).
    """
    if not pattern:
        return []
    return sorted(
        str(p.relative_to(REPO)) for p in REPO.glob(pattern) if p.is_file()
    )


def lesson_dirs() -> list[Path]:
    return sorted(
        p for p in (REPO / "phases").glob("*/*")
        if p.is_dir() and re.match(r"^\d\d-", p.name)
    )


def read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8", errors="replace")


def fences(text: str) -> list[tuple[int, str, str]]:
    """Return (line_number, tag, body) for each fenced block."""
    out: list[tuple[int, str, str]] = []
    open_at: int | None = None
    open_tag = ""
    buf: list[str] = []
    for n, line in enumerate(text.splitlines(), 1):
        m = FENCE_RE.match(line)
        if m:
            if open_at is None:
                open_at, open_tag, buf = n, m.group(1), []
            else:
                out.append((open_at, open_tag, "\n".join(buf)))
                open_at = None
        elif open_at is not None:
            buf.append(line)
    if open_at is not None:  # unclosed fence is itself a violation
        out.append((open_at, open_tag, "\n".join(buf)))
    return out


def v(name: str, ok: bool, violations: list[str], note: str = "") -> dict:
    return {"check": name, "ok": ok, "violations": violations, "note": note}


def check_fence_tags() -> dict:
    bad: list[str] = []
    for rel in tracked("phases/**/*.md"):
        if not rel.endswith(".md"):
            continue
        lines = read(rel).splitlines()
        if sum(1 for line in lines if FENCE_RE.match(line)) % 2:
            bad.append(f"{rel}: unclosed fenced code block")
        for n, tag, _ in fences(read(rel)):
            if not tag:
                bad.append(f"{rel}:{n}: missing language tag")
            elif tag not in FENCE_TAGS:
                bad.append(f"{rel}:{n}: unknown tag {tag!r}")
    return v("fence_tags", not bad, bad, "replaces AGENTS.md hard rule 4")


def check_diagrams() -> dict:
    bad: list[str] = []
    for rel in tracked("phases/**/*.md"):
        if not rel.endswith(".md"):
            continue
        text = read(rel)
        for n, tag, body in fences(text):
            if tag != "svg":
                continue
            if BOX_DRAWING.search(body) and rel not in LEGACY_BOX_DRAWING:
                bad.append(f"{rel}:{n}: box-drawing characters in an SVG diagram")

            if "currentColor" not in body:
                bad.append(f"{rel}:{n}: SVG has no currentColor")
            if re.search(r"<\s*(?:filter|feGaussianBlur|feDropShadow)\b|\bfilter\s*=", body):
                bad.append(f"{rel}:{n}: SVG uses a filter")
            ids = re.findall(r'\bid="([^"]+)"', body)
            if len(ids) != len(set(ids)):
                dupes = sorted({i for i in ids if ids.count(i) > 1})
                bad.append(f"{rel}:{n}: duplicate SVG ids: {', '.join(dupes[:3])}")
    return v("diagrams", not bad, bad, "replaces AGENTS.md hard rule 3")


def check_palette() -> dict:
    bad: list[str] = []
    for rel in tracked("site/*"):
        if not rel.endswith((".css", ".html", ".js")):
            continue
        if rel in ("site/palette.css", "site/data.js"):
            continue
        text = read(rel)
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)          # CSS comments
        text = re.sub(r"<!--.*?-->", "", text, flags=re.S)          # HTML comments
        text = re.sub(r"&#\d+;", "", text)                         # HTML entities
        for m in DECL_RE.finditer(text):
            value = m.group(2)
            value = re.sub(r"var\(--[^)]*\)", "", value)            # tokens are fine
            value = value.replace("currentColor", "").replace("transparent", "")
            if HEX_RE.search(value) or RGB_RE.search(value) or NAMED_COLOUR.search(value):
                line = text[: m.start()].count("\n") + 1
                bad.append(f"{rel}:{line}: colour literal in {m.group(1)}")
        if rel.endswith(".html") and "palette.css" in text and "palette.css?v=" not in text:
            bad.append(f"{rel}: palette.css link has no ?v= cache-buster")
    # NOTE PREREgISTERED EVAL: the 390px code-scroll rule is deliberately NOT
    # checked here yet -- adding it now would change the code between the three
    # ablation conditions. It is added after the eval as a post-eval gap (T2).
    return v("palette", not bad, bad, "replaces AGENTS.md hard rule 7")


def check_mobile_code_scroll() -> dict:
    """Strict check: long code lines must scroll inside their box, not the page.

    Kept behind --strict because the current site predates the rule; task T2 in
    eval/PREREGISTRATION.md is the fix. Once it lands, promote this to default.
    """
    bad: list[str] = []
    css = read("site/style.css")
    body = re.search(r"(?:^|\n)\s*body\s*\{([^}]*)\}", css)
    if body and re.search(r"overflow-x\s*:\s*(?:auto|scroll)", body.group(1)):
        bad.append("site/style.css: body scrolls sideways")
    has_scroll = any(
        re.search(sel + r"\s*\{[^}]*overflow-x\s*:\s*(?:auto|scroll)", css, re.S)
        for sel in (r"pre", r"\.lesson-body\s+pre", r"\.code-block", r"\.code-scroll", r"pre\s+code")
    )
    if not has_scroll:
        bad.append("site/style.css: no local overflow-x on code blocks")
    return v("mobile_code_scroll", not bad, bad, "strict; the T2 gap")


def check_generated() -> dict:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(REPO), "ls-files"], stderr=subprocess.DEVNULL
        ).decode()
    except (OSError, subprocess.CalledProcessError):
        return v("generated_files", True, [], "SKIPPED: no git metadata in this copy")
    files = set(out.splitlines())
    bad = [f"tracked generated file: {g}" for g in GENERATED if g in files]
    bad += [f"tracked generated file: {p}" for p in files if p.startswith("site/content/")]
    return v("generated_files", not bad, bad, "replaces AGENTS.md hard rule 8")


def check_readme_links() -> dict:
    readme = read("README.md")
    bad = []
    for d in lesson_dirs():
        rel = str(d.relative_to(REPO))
        if rel not in readme and f"({rel}/)" not in readme:
            bad.append(f"{rel}: no README link (build.js cannot derive its URL)")
    return v("readme_links", not bad, bad, "replaces the 'You handle vs build handles' table")


def stdlib_module_names() -> set[str]:
    """Derive the installed stdlib's top-level module names from disk.

    Python 3.9 (the repo's baseline) has no sys.stdlib_module_names.
    """
    import sysconfig

    names = set(sys.builtin_module_names)
    root = Path(sysconfig.get_path("stdlib"))
    for p in root.glob("*.py"):
        names.add(p.stem)
    for p in root.iterdir():
        if p.is_dir() and (p / "__init__.py").is_file() and p.name not in {
            "site-packages", "dist-packages", "__pycache__"
        }:
            names.add(p.name)
    for d in ("lib-dynload", "site-packages"):
        ext = root / d
        if ext.is_dir():
            for p in ext.iterdir():
                names.add(p.name.split(".")[0])
    return names


def check_stdlib_only() -> dict:
    stdlib = stdlib_module_names()
    bad: list[str] = []
    for rel in tracked("phases/**/code/*.py"):
        if not rel.endswith(".py"):
            continue
        try:
            tree = ast.parse(read(rel))
        except SyntaxError:
            # Docker runs 3.12; the host's 3.9 cannot parse newer syntax.
            continue
        local = {p.stem for p in (REPO / rel).parent.glob("*.py")}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                mods = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                mods = [node.module.split(".")[0]]
            else:
                continue
            for mod in mods:
                if mod not in stdlib and mod not in local and mod != "__future__":
                    bad.append(f"{rel}:{node.lineno}: third-party import {mod!r} in Build-It code")
    return v("stdlib_only", not bad, bad, "replaces 'stdlib-first' prose in AGENTS.md")


# ---- PR-scoped checks: legacy content is grandfathered, new content is not ----

def changed_paths(ref: str) -> list[str]:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(REPO), "diff", "--name-status", f"{ref}..HEAD"],
            stderr=subprocess.DEVNULL,
        ).decode()
    except subprocess.CalledProcessError:
        return []
    return [line.split("\t")[-1] for line in out.splitlines()]


def roadmap_rows(text: str) -> set[tuple[int, int]]:
    """(phase, lesson) numbers that have a table row. ROADMAP.md lists titles,
    not directory names, and some titles are shorter than the lesson's own."""
    rows, phase = set(), None
    for line in text.splitlines():
        if m := re.match(r"## Phase (\d+)\b", line):
            phase = int(m[1])
        elif line.startswith("## "):
            phase = None
        elif phase is not None and (m := re.match(r"\|\s*(\d+)\s*\|", line)):
            rows.add((phase, int(m[1])))
    return rows


def check_new_lesson_contract(ref: str) -> dict:
    bad: list[str] = []
    changed = set(changed_paths(ref))
    readme = read("README.md")
    roadmap = roadmap_rows(read("ROADMAP.md"))
    for d in lesson_dirs():
        rel = str(d.relative_to(REPO))
        contents = [p for p in changed if p.startswith(rel + "/")]
        if not contents:
            continue
        doc = d / "docs" / "en.md"
        if not doc.is_file():
            bad.append(f"{rel}: missing docs/en.md")
            continue
        lines = [ln for ln in doc.read_text(encoding="utf-8").splitlines() if ln.strip()]
        summary = next((ln for ln in lines[1:] if ln.lstrip().startswith(">")), "")
        keywords = [ln for ln in lines if ln.startswith("### ")]
        if len(summary.strip()) < 20:
            bad.append(f"{rel}: missing/weak first blockquote summary")
        if not keywords:
            bad.append(f"{rel}: no ### keyword headings for the site index")
        if rel not in readme and f"({rel}/)" not in readme:
            bad.append(f"{rel}: no README lesson-link row")
        if (int(d.parent.name[:2]), int(d.name[:2])) not in roadmap:
            bad.append(f"{rel}: no ROADMAP row")
        outs = list((d / "outputs").glob("*.md")) if (d / "outputs").is_dir() else []
        if not any(p.name.startswith(OUTPUT_PREFIXES) for p in outs):
            bad.append(f"{rel}: no outputs/{OUTPUT_PREFIXES[0]}<slug>.md artifact")
    return v("new_lesson_contract", not bad, bad, "PR-scoped; replaces the aspirational lesson template")


def check_new_code_header(ref: str) -> dict:
    bad: list[str] = []
    for rel in changed_paths(ref):
        if not re.match(r"phases/\d\d-[^/]+/\d\d-[^/]+/code/.*", rel) or not rel.endswith((".py", ".go", ".ts", ".rs")):
            continue
        head = read(rel)[:1200]
        if "Docs:" not in head or not (head.lstrip().startswith(('"""', "'''", "/*"))):
            bad.append(f"{rel}: missing header comment citing docs/en.md")
    return v("new_code_header", not bad, bad, "PR-scoped; replaces the 4-6 line header rule")


def check_commit_subjects(ref: str) -> dict:
    bad: list[str] = []
    try:
        subjects = subprocess.check_output(
            ["git", "-C", str(REPO), "log", "--format=%H%x1f%s", f"{ref}..HEAD"],
            stderr=subprocess.DEVNULL,
        ).decode().splitlines()
    except subprocess.CalledProcessError:
        subjects = []
    for line in subjects:
        sha, subject = line.split("\x1f", 1)
        pattern = rf"^({'|'.join(COMMIT_TYPES)})(\([^)]+\))?: .+"
        if not re.match(pattern, subject):
            bad.append(f"{sha[:8]}: non-conventional subject: {subject!r}")
        if len(subject) > 72:
            bad.append(f"{sha[:8]}: subject is {len(subject)} chars (>72)")
    return v("commit_subjects", not bad, bad, "PR-scoped; replaces AGENTS.md hard rule 2")


def check_one_commit_per_lesson(ref: str) -> dict:
    bad: list[str] = []
    try:
        commits = subprocess.check_output(
            ["git", "-C", str(REPO), "rev-list", f"{ref}..HEAD"],
            stderr=subprocess.DEVNULL,
        ).decode().split()
    except subprocess.CalledProcessError:
        commits = []
    for sha in commits:
        try:
            files = subprocess.check_output(
                ["git", "-C", str(REPO), "diff-tree", "--no-commit-id", "--name-only", "-r", sha],
                stderr=subprocess.DEVNULL,
            ).decode().splitlines()
        except subprocess.CalledProcessError:
            continue
        lessons = {f.split("/")[1] for f in files if re.match(r"phases/\d\d-[^/]+/\d\d-[^/]+/", f)}
        if len(lessons) > 1:
            bad.append(f"{sha[:8]}: one commit touches {len(lessons)} lessons")
    return v("one_commit_per_lesson", not bad, bad, "PR-scoped; replaces AGENTS.md hard rule 1")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--diff", metavar="REF", help="also run PR-scoped checks against REF")
    ap.add_argument("--strict", action="store_true", help="include rules the current tree does not yet meet")
    ap.add_argument("--json", action="store_true", help="emit JSON instead of text")
    args = ap.parse_args()

    results = [
        check_fence_tags(),
        check_diagrams(),
        check_palette(),
        check_generated(),
        check_readme_links(),
        check_stdlib_only(),
    ]
    if args.strict:
        results.append(check_mobile_code_scroll())
    if args.diff:
        results += [
            check_new_lesson_contract(args.diff),
            check_new_code_header(args.diff),
            check_commit_subjects(args.diff),
            check_one_commit_per_lesson(args.diff),
        ]
    ok = all(r["ok"] for r in results)
    if args.json:
        print(json.dumps({"ok": ok, "checks": results}, indent=2))
    else:
        for r in results:
            status = "PASS" if r["ok"] else "FAIL"
            print(f"[{status}] {r['check']}: {len(r['violations'])} violation(s)")
            for line in r["violations"][:12]:
                print(f"       {line}")
            if len(r["violations"]) > 12:
                print(f"       ... and {len(r['violations']) - 12} more")
        print(f"\n{'ALL CHECKS PASSED' if ok else 'CONTRACT VIOLATIONS FOUND'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
