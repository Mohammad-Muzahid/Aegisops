"""How a project runs given test files: pytest for Python; Vitest, Jest, Mocha, Playwright or Node's own runner for JS."""

import json
from pathlib import Path

_RUNNERS = (
    ("vitest", ["npx", "--no-install", "vitest", "run"]),
    ("jest", ["npx", "--no-install", "jest"]),
    ("@playwright/test", ["npx", "--no-install", "playwright", "test"]),
    ("mocha", ["npx", "--no-install", "mocha"]),
)


def _package_dir(root: Path, file: str) -> Path:
    for folder in (root / file).parents:
        if (folder / "package.json").is_file():
            return folder
        if folder == root:
            break
    return root


def _runner(folder: Path) -> list[str]:
    try:
        data = json.loads((folder / "package.json").read_text())
        used = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
    except (OSError, ValueError, TypeError, AttributeError):
        used = {}
    return next((command for name, command in _RUNNERS if name in used), ["node", "--test"])


def plan(root: Path, files: list[str]) -> list[tuple[Path, list[str]]]:
    """(folder, command) pairs that run exactly these test files."""
    out: list[tuple[Path, list[str]]] = []
    python = [f for f in files if f.split("::", 1)[0].endswith(".py")]
    if python:
        out.append((root, ["pytest", *python]))
    folders: dict[Path, list[str]] = {}
    for f in files:
        if f not in python:
            folder = _package_dir(root, f)
            folders.setdefault(folder, []).append(str((root / f).relative_to(folder)))
    out += [(folder, [*_runner(folder), *names]) for folder, names in folders.items()]
    return out


def commands(root: Path, files: list[str]) -> list[str]:
    """The same as text a person can paste, from the repository's top folder."""
    lines = []
    for folder, command in plan(root, files):
        text = " ".join(c for c in command if c != "--no-install")
        lines.append(text if folder == root else f"(cd {folder.relative_to(root)} && {text})")
    return lines
