"""Pre-release safety scanner: blocks personal paths, local DBs, secrets, and data files from Git."""
from __future__ import annotations
import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SKIP_DIRS = {
    ".git", ".venv", "node_modules", "dist", "release", "data",
    "__pycache__", ".pytest_cache", "build",
}
SCAN_EXTS = {
    ".py", ".ts", ".tsx", ".js", ".jsx", ".json", ".md", ".yml", ".yaml",
    ".toml", ".txt", ".ps1", ".bat", ".sh", ".example", ".html", ".css",
}
FORBIDDEN_FILE_PATTERNS = [
    re.compile(r"(^|/)\.env$", re.I),
    re.compile(r"(^|/)\.env\.(?!example$)", re.I),
    re.compile(r"\.db(-wal|-shm)?$", re.I),
    re.compile(r"\.lnk$", re.I),
    re.compile(r"\.log$", re.I),
    re.compile(r"^data/", re.I),
]
FORBIDDEN_CONTENT_PATTERNS = [
    ("Hardcoded Windows user path", re.compile(r"C:\\\\?Users\\\\?[A-Za-z0-9_.-]+", re.I)),
    ("Personal workspace path", re.compile(r"多媒体运营")),
    ("Hardcoded local node path", re.compile(r"D:\\\\?bin\\\\?node\.exe", re.I)),
    ("Personal nickname", re.compile(r"Luck04")),
    ("OpenAI/Zhipu/GitHub live key", re.compile(r"(sk-[A-Za-z0-9_\-]{20,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})")),
    ("Zhipu id.secret token", re.compile(r"\b[0-9a-f]{32}\.[A-Za-z0-9]{12,}\b")),
]
# Allow self-references inside this scanner script
SELF_REL = "scripts/check_release_safety.py"


def _candidate_files(use_git: bool) -> list[Path]:
    if use_git and (ROOT / ".git").exists():
        r = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
            cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        if r.returncode == 0:
            return [ROOT / line.strip() for line in r.stdout.splitlines() if line.strip()]
    out: list[Path] = []
    for p in ROOT.rglob("*"):
        if not p.is_file():
            continue
        rel_parts = p.relative_to(ROOT).parts
        if any(part in SKIP_DIRS for part in rel_parts):
            continue
        out.append(p)
    return out


def scan(use_git: bool = False) -> list[str]:
    violations: list[str] = []
    for p in _candidate_files(use_git):
        rel = p.relative_to(ROOT).as_posix()
        for pat in FORBIDDEN_FILE_PATTERNS:
            if pat.search(rel):
                violations.append(f"[FORBIDDEN FILE] {rel}")
                break
        if rel == SELF_REL or p.suffix.lower() not in SCAN_EXTS:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for idx, line in enumerate(text.splitlines(), 1):
            for label, pat in FORBIDDEN_CONTENT_PATTERNS:
                if pat.search(line):
                    violations.append(f"[{label}] {rel}:{idx}")
    return violations


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--git", action="store_true", help="Scan git tracked/unignored files")
    args = ap.parse_args()
    issues = scan(use_git=args.git)
    if issues:
        print("Release safety check FAILED:")
        for item in issues:
            print("  -", item)
        return 1
    print("Release safety check PASSED: 0 privacy/secret issues found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
