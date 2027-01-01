from fnmatch import fnmatchcase
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "dist"
IGNORE_FILE = ROOT / ".assetignore"

# These paths are always excluded, even if .assetignore is misconfigured.
FORBIDDEN_DIRS = {
    ".git",
    ".github",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    "node_modules",
    "backend",
}


def load_patterns() -> list[str]:
    if not IGNORE_FILE.exists():
        return []

    return [
        line.strip()
        for line in IGNORE_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def is_forbidden(relative: str) -> bool:
    path = Path(relative)

    if any(part in FORBIDDEN_DIRS for part in path.parts):
        return True

    # Never package real or example environment files.
    if path.name == ".env" or path.name.startswith(".env."):
        return True

    return False


def is_ignored(relative: str, patterns: list[str]) -> bool:
    ignored = False
    parts = Path(relative).parts

    for pattern in patterns:
        negate = pattern.startswith("!")
        rule = pattern[1:] if negate else pattern
        rule = rule.rstrip("/")

        if not rule:
            continue

        # Directory rules apply to every descendant.
        matched = (
            fnmatchcase(relative, rule)
            or relative == rule
            or relative.startswith(rule + "/")
            or any(fnmatchcase(part, rule) for part in parts)
        )

        if matched:
            ignored = not negate

    return ignored


def main() -> None:
    if not (ROOT / "frontend" / "index.html").is_file():
        raise FileNotFoundError("Required file is missing: frontend/index.html")

    patterns = load_patterns()

    if OUTPUT.exists():
        shutil.rmtree(OUTPUT)
    OUTPUT.mkdir(parents=True)

    copied = 0
    skipped = 0

    for source in ROOT.rglob("*"):
        if source == OUTPUT or OUTPUT in source.parents:
            continue

        # Avoid following symlinks into paths outside the project.
        if source.is_symlink() or not source.is_file():
            continue

        relative = source.relative_to(ROOT).as_posix()

        if is_forbidden(relative) or is_ignored(relative, patterns):
            skipped += 1
            continue

        target = OUTPUT / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        copied += 1

    # Fail closed if a forbidden file somehow reached the output.
    leaked = [
        path.relative_to(OUTPUT).as_posix()
        for path in OUTPUT.rglob("*")
        if path.is_file()
        and is_forbidden(path.relative_to(OUTPUT).as_posix())
    ]

    if leaked:
        shutil.rmtree(OUTPUT)
        raise RuntimeError(
            "Build aborted: forbidden files found in output: "
            + ", ".join(leaked)
        )

    print(
        f"Build complete: {copied} files copied, "
        f"{skipped} files ignored. Output: {OUTPUT}"
    )


if __name__ == "__main__":
    main()
