"""Take one player file from a pull request, or refuse it. Prints the player's name, or nothing
if the pull request changes several files and so is not an entry. Used by .github/workflows/arena.yml.

Everything else, including the scoring code, comes from the base branch, so a pull request cannot
change how it is scored.
"""
import re
import subprocess
import sys
from pathlib import Path

ENTRY = re.compile(r"arena/players/([a-z0-9_]{1,40})\.py")
MAX_BYTES = 50_000


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def problem(changes, tree_line, size):
    """`changes` is `git diff --name-status` as lines. Returns why the entry is refused, or None."""
    if len(changes) != 1:
        return f"it changes {len(changes)} files. An entry must change exactly one, arena/players/<name>.py"
    status, _, path = changes[0].partition("\t")
    if not ENTRY.fullmatch(path):
        return "the changed file is not arena/players/<name>.py, with only a-z, 0-9 and _ in the name"
    if status not in ("A", "M"):
        return "it does not add or change a player"
    if not tree_line.startswith("100644 blob "):
        return "the player must be an ordinary file"
    if size > MAX_BYTES:
        return f"the player is larger than {MAX_BYTES // 1000} KB"
    return None


def main(base, entry):
    changes = git("diff", "--name-status", "--no-renames", f"{base}...{entry}").decode().splitlines()
    if len(changes) != 1:  # ordinary work on the project, or a mistake: there is no one player to score
        print(f"{len(changes)} files changed. An entry changes exactly one, arena/players/<name>.py", file=sys.stderr)
        return
    path = changes[0].partition("\t")[2]
    line = git("ls-tree", entry, "--", path).decode()
    size = int(git("cat-file", "-s", f"{entry}:{path}")) if line else 0
    if why := problem(changes, line, size):
        raise SystemExit(f"This is not an Arena entry: {why}.")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(git("cat-file", "blob", f"{entry}:{path}"))
    print(ENTRY.fullmatch(path)[1])


if __name__ == "__main__":
    main(*sys.argv[1:3])
