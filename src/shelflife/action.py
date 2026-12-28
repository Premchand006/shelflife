"""What the GitHub Action runs: `python -m shelflife.action`. All input comes from the environment.

BUNDLE                the .shelf file to check
FAIL_ON_RECOMPILE     "true" ends the job with an error when the answer is RECOMPILE
SHELFLIFE_FETCH       "false" skips the download; used by this project's own CI
SHELFLIFE_DAY         check a past day; used by this project's own CI
"""

from __future__ import annotations

import json
import os
import secrets
import sys
from pathlib import Path

from . import bundle, fetch


def append(variable: str, text: str):
    """Write to one of the files that GitHub names in the environment, if it is there."""
    if path := os.environ.get(variable):
        with open(path, "a", encoding="utf-8") as f:
            f.write(text)


def output(name: str, value: str):
    """A random end marker, so no value can add an output of its own."""
    end = f"end-{secrets.token_hex(16)}"
    append("GITHUB_OUTPUT", f"{name}<<{end}\n{value}\n{end}\n")


def flag(name: str, default: str) -> bool:
    value = (os.environ.get(name) or default).strip().lower()
    if value not in ("true", "false"):
        raise bundle.InputError(f"{name.lower().replace('_', '-')} must be true or false, not {value!r}")
    return value == "true"


def main() -> int:
    try:
        fail = flag("FAIL_ON_RECOMPILE", "false")
        b = bundle.read_bundle(Path(os.environ.get("BUNDLE") or "no bundle given"))
        if flag("SHELFLIFE_FETCH", "true"):
            fetch.fetch_latest()
        h = fetch.newest_history(b.chip)
        day = int(os.environ["SHELFLIFE_DAY"]) if os.environ.get("SHELFLIFE_DAY") else None
        a, _ = bundle.check(b, h, day)
    except (bundle.InputError, fetch.DataError, OSError) as exc:
        print(f"shelflife: {exc}.", file=sys.stderr)
        append("GITHUB_STEP_SUMMARY", "## Keep or recompile?\n\nThe check could not run. See the log.\n")
        return 2
    Path("freshness.json").write_text(json.dumps(bundle.badge(a)) + "\n", encoding="utf-8")
    output("verdict", a.answer)
    output("reason", a.reason)
    append("GITHUB_STEP_SUMMARY", f"""## Keep or recompile? {a.answer}

{a.reason}

| | |
| --- | --- |
| Chip | `{a.chip}` |
| Answer for | {a.date} |
| Compiled on | {a.compiled_on} |
| Newest data | {a.data_date} |

{a.next_step} {a.warning or ''}

Computed from IBM calibration data. Nothing ran on a quantum computer.
""")
    print(f"{a.answer}: {a.reason}")
    return int(fail and a.answer == "RECOMPILE")


if __name__ == "__main__":
    sys.exit(main())
