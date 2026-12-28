# Show megabytes while downloading

**Goal.** `fetch --latest` prints only 25%, 50%, 75% and 100%.

**Files to touch**

- `src/shelflife/fetch.py`
- `tests/test_bundle.py`

**Finish line.** Each progress line also shows megabytes done and in total, for example `50% (63 of 125 MB)`. It still works if the server does not send a size, and a test covers that.

**Before you start.** Read [CONTRIBUTING.md](../../CONTRIBUTING.md) and say in the issue that you are working on it. Run `uv run pytest` before you open the pull request.
