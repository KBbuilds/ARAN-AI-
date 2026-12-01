"""Repository guardrail checks for ARAN AI (Phase 0+).

Verifies:
1. Single Git branch (`main` only).
2. Repository size (tracked/non-ignored files and `.git`) strictly below 10 MB.
3. No committed or staged secrets, `.env` files, large datasets, or model weights.
4. Essential `.gitignore` safety rules exist.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

MAX_REPO_BYTES = 10 * 1024 * 1024  # 10 MB strict limit
FORBIDDEN_EXTENSIONS = {
    ".pt",
    ".pth",
    ".onnx",
    ".safetensors",
    ".ckpt",
    ".h5",
    ".pb",
    ".tflite",
    ".weights",
    ".tif",
    ".tiff",
    ".geotiff",
    ".mp4",
    ".avi",
    ".mov",
    ".mkv",
    ".webm",
    ".db",
    ".sqlite",
    ".sqlite3",
    ".pem",
    ".key",
}
SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z\-_]{35}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
]
REQUIRED_GITIGNORE_ENTRIES = [
    ".env",
    ".venv/",
    "node_modules/",
    "local_storage/",
    "*.onnx",
    "*.pt",
    "*.tif",
    "*.mp4",
]


def _run_git(repo_root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def check_single_branch(repo_root: Path) -> list[str]:
    """Ensure Git is initialized and strictly uses a single branch named `main`."""
    errors: list[str] = []
    if not (repo_root / ".git").exists():
        return ["Missing .git directory. Initialize Git with `git init -b main`."]

    head_branch = _run_git(repo_root, "symbolic-ref", "--short", "HEAD")
    if head_branch != "main":
        errors.append(f"Active branch is '{head_branch}', expected 'main'.")

    branches_raw = _run_git(repo_root, "branch", "--format=%(refname:short)")
    branches = [b for b in branches_raw.splitlines() if b.strip()]
    if len(branches) > 1 or (branches and branches != ["main"]):
        errors.append(f"Only one branch ('main') is allowed, found: {branches}")

    remote_raw = _run_git(repo_root, "branch", "-r", "--format=%(refname:short)")
    remote_branches = [b for b in remote_raw.splitlines() if b.strip() and not b.endswith("/main")]
    if remote_branches:
        errors.append(f"Unexpected remote non-main branches found: {remote_branches}")

    return errors


def check_repo_size_and_files(repo_root: Path) -> tuple[list[str], dict[str, int]]:
    """Measure non-ignored files and `.git` size; reject forbidden extensions or secrets."""
    errors: list[str] = []
    files_raw = _run_git(repo_root, "ls-files", "--cached", "--others", "--exclude-standard")
    candidate_files = [repo_root / line for line in files_raw.splitlines() if line.strip()]

    worktree_bytes = 0
    for path in candidate_files:
        if not path.is_file():
            continue
        size = path.stat().st_size
        worktree_bytes += size

        rel = path.relative_to(repo_root).as_posix()
        if rel == ".env" or rel.startswith(".env.") and rel != ".env.example":
            errors.append(f"Secret file '{rel}' must not be tracked or non-ignored.")

        if path.suffix.lower() in FORBIDDEN_EXTENSIONS:
            errors.append(f"Forbidden large/secret file extension in '{rel}'.")

        if size <= 1_000_000:
            try:
                content = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                content = ""
            for pattern in SECRET_PATTERNS:
                if pattern.search(content):
                    errors.append(f"Potential secret detected in '{rel}'.")

    git_bytes = sum(
        p.stat().st_size for p in (repo_root / ".git").rglob("*") if p.is_file()
    )
    total_bytes = worktree_bytes + git_bytes
    if total_bytes >= MAX_REPO_BYTES:
        errors.append(
            f"Repository size {total_bytes / (1024 * 1024):.2f} MB reaches/exceeds 10 MB limit."
        )

    stats = {
        "file_count": len(candidate_files),
        "worktree_bytes": worktree_bytes,
        "git_bytes": git_bytes,
        "total_bytes": total_bytes,
    }
    return errors, stats


def check_gitignore(repo_root: Path) -> list[str]:
    """Verify `.gitignore` exists and contains required safety patterns."""
    gitignore = repo_root / ".gitignore"
    if not gitignore.exists():
        return ["Missing .gitignore file."]

    lines = {line.strip() for line in gitignore.read_text(encoding="utf-8").splitlines()}
    missing = [entry for entry in REQUIRED_GITIGNORE_ENTRIES if entry not in lines]
    if missing:
        return [f".gitignore is missing required entries: {missing}"]
    return []


def run_all_checks(repo_root: Path) -> tuple[bool, list[str], dict[str, int]]:
    """Run all repository guardrails and return `(passed, errors, stats)`."""
    errors: list[str] = []
    errors.extend(check_single_branch(repo_root))
    errors.extend(check_gitignore(repo_root))
    file_errors, stats = check_repo_size_and_files(repo_root)
    errors.extend(file_errors)
    return len(errors) == 0, errors, stats


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    passed, errors, stats = run_all_checks(repo_root)
    total_kb = stats["total_bytes"] / 1024
    print(
        f"ARAN AI Guardrails -> files={stats['file_count']}, "
        f"worktree={stats['worktree_bytes']} B, git={stats['git_bytes']} B, "
        f"total={total_kb:.2f} KB (< 10240 KB limit)"
    )
    if not passed:
        for err in errors:
            print(f"FAIL: {err}", file=sys.stderr)
        return 1
    print("PASS: All Phase 0 repository guardrails satisfied.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
