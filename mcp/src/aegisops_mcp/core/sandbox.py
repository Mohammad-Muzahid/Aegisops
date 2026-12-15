"""Path sandbox: every file a tool touches must resolve inside an allowed root.

Purpose:
    Prevent path traversal (`../../etc/passwd`), symlink escapes and access to folders nobody configured.
Who calls it:
    Every tool that takes a repository or a file path.
How to modify:
    Keep the check on the resolved (real) path; never on the string the client sent.
"""

from pathlib import Path

from aegisops_mcp.core.config import McpSettings
from aegisops_mcp.core.errors import PathNotAllowedError

# folders that are never read, even inside a root
SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", ".venv", "venv", "__pycache__", ".mypy_cache", ".ruff_cache",
    ".pytest_cache", ".next", "dist", "build", ".tox", ".idea", ".vscode", "coverage", "htmlcov",
    "vendor", "site-packages", ".turbo", ".vercel", ".cache", ".code-review-graph", ".claude",
}  # fmt: skip
# files that may hold secrets: listed by name only, never read by the code tools
SECRET_FILES = {
    ".env",
    ".env.local",
    ".env.production",
    "id_rsa",
    "id_ed25519",
    ".npmrc",
    ".pypirc",
    ".netrc",
}
SECRET_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".ppk", ".keystore")


def resolve_repo(repo: str, settings: McpSettings) -> Path:
    """The repository folder, resolved, after checking it lies inside an allowed root."""
    if "\x00" in repo:
        raise PathNotAllowedError("Invalid path")
    path = Path(repo).expanduser()
    if not path.is_absolute():
        path = settings.roots[0] / path
    real = path.resolve()
    for root in settings.roots:
        if real == root.resolve() or real.is_relative_to(root.resolve()):
            if not real.is_dir():
                raise PathNotAllowedError(f"{repo} is not a folder")
            return real
    raise PathNotAllowedError(f"{repo} is outside the folders this server may read")


def resolve_file(repo: Path, relative: str) -> Path:
    """A file inside `repo`, refusing anything that escapes it."""
    if "\x00" in relative or Path(relative).is_absolute():
        raise PathNotAllowedError("Give a path relative to the repository")
    real = (repo / relative).resolve()
    if not real.is_relative_to(repo):
        raise PathNotAllowedError(f"{relative} is outside the repository")
    if is_secret_file(real):
        raise PathNotAllowedError(f"{relative} may contain secrets and is not read")
    return real


def is_secret_file(path: Path) -> bool:
    name = path.name.lower()
    return name in SECRET_FILES or name.startswith(".env.") or name.endswith(SECRET_SUFFIXES)


def walk(repo: Path, max_files: int, suffixes: tuple[str, ...] | None = None) -> list[Path]:
    """Files under `repo` (skipping vendored, cache and secret files), in a stable order."""
    out: list[Path] = []
    stack = [repo]
    while stack and len(out) < max_files:
        current = stack.pop()
        try:
            entries = sorted(current.iterdir(), reverse=True)
        except OSError:
            continue
        for entry in entries:
            if entry.is_symlink():
                continue  # a link could point outside the repository
            if entry.is_dir():
                if entry.name not in SKIP_DIRS:
                    stack.append(entry)
            elif not is_secret_file(entry) and (suffixes is None or entry.suffix in suffixes):
                out.append(entry)
    return sorted(out)[:max_files]
