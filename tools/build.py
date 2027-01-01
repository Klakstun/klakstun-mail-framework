from pathlib import Path
import fnmatch
import shutil

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "dist"
IGNORE_FILE = ROOT / ".assetignore"


def load_patterns() -> list[str]:
    if not IGNORE_FILE.exists():
        return []
    return [
        line.strip()
        for line in IGNORE_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def is_ignored(relative: str, patterns: list[str]) -> bool:
    ignored = False
    for pattern in patterns:
        negate = pattern.startswith("!")
        rule = pattern[1:] if negate else pattern
        matched = fnmatch.fnmatch(relative, rule) or relative.startswith(rule.rstrip("/") + "/")
        if matched:
            ignored = not negate
    return ignored


def main() -> None:
    patterns = load_patterns()
    if OUTPUT.exists():
        shutil.rmtree(OUTPUT)
    OUTPUT.mkdir(parents=True)

    copied = 0
    for source in ROOT.rglob("*"):
        if not source.is_file() or OUTPUT in source.parents:
            continue
        relative = source.relative_to(ROOT).as_posix()
        if is_ignored(relative, patterns):
            continue
        target = OUTPUT / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        copied += 1

    print(f"Build complete: {copied} files copied to {OUTPUT}")


if __name__ == "__main__":
    main()
