"""Claude Haiku 5.5 through ``claude -p``. Every reply is saved, so no call repeats (R10, R12).

Billing: the child process uses the signed-in plan. ANTHROPIC_API_KEY is removed from
its environment because ``-p`` would otherwise always bill that key. The paid backup is
used only when SHELFLIFE_USE_API=1 and SHELFLIFE_API_KEY are both set, capped at $5.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .chip import ROOT

MODEL = "claude-haiku-5-5"
REPLIES = ROOT / "results" / "llm_replies"
API_CAP_USD = 5.0
CALL_TIMEOUT = 150


class UsageLimit(RuntimeError):
    """The plan's limit was reached. Saved replies let the run resume later."""


class LLMError(RuntimeError):
    pass


class MissingReply(LLMError):
    """Offline mode was asked for a reply that was never saved."""


def find_claude() -> str:
    path = os.environ.get("SHELFLIFE_CLAUDE") or shutil.which("claude")
    # a Windows .cmd or .ps1 wrapper passes arguments through a shell that mangles JSON
    if path and Path(path).suffix.lower() not in (".cmd", ".bat", ".ps1"):
        return path
    pattern = "anthropic.claude-code-*/resources/native-binary/claude*"
    found = sorted((Path.home() / ".vscode" / "extensions").glob(pattern),
                   key=lambda p: p.stat().st_mtime)
    if not found:
        raise LLMError("Claude Code was not found; install it or set SHELFLIFE_CLAUDE")
    return str(found[-1])


def parse_result(stdout: str, returncode: int, stderr: str = "") -> tuple[dict, float]:
    try:
        d = json.loads(stdout)
    except ValueError:
        raise LLMError(f"exit {returncode}, no JSON: {(stderr or stdout)[:300]}") from None
    text = d.get("result") or "; ".join(map(str, d.get("errors", [])))
    failed = bool(d.get("is_error") or returncode)
    if failed and re.search(r"hit your .*limit", text):
        raise UsageLimit(text)
    if failed or d.get("subtype") != "success":
        raise LLMError(f"exit {returncode} {d.get('subtype')}: {text[:300]}")
    if not isinstance(d.get("structured_output"), dict):
        raise LLMError("the reply has no structured output")
    return d["structured_output"], float(d.get("total_cost_usd") or 0)


def child_env() -> tuple[dict[str, str], bool]:
    env = {k: v for k, v in os.environ.items()
           if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "SHELFLIFE_API_KEY")}
    paid = os.environ.get("SHELFLIFE_USE_API") == "1" and bool(os.environ.get("SHELFLIFE_API_KEY"))
    if paid:
        env["ANTHROPIC_API_KEY"] = os.environ["SHELFLIFE_API_KEY"]
    return env, paid


class Claude:
    """Callable LLM with a permanent reply store. ``offline=True`` never makes a call."""

    def __init__(self, store: Path = REPLIES, offline: bool = False, runner=None):
        self.store, self.offline = Path(store), offline
        self.runner = runner or self._run
        self.new_calls = 0

    def ask(self, role: str, system: str, prompt: str, schema: dict, tag: str = "") -> dict:
        """``tag`` separates calls that share a prompt but should differ."""
        body = json.dumps([MODEL, role, system, prompt, schema, tag], sort_keys=True)
        path = self.store / f"{role}-{hashlib.sha256(body.encode()).hexdigest()[:24]}.json"
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))["reply"]
        if self.offline:
            raise MissingReply(f"no saved reply for {role} ({path.name})")
        reply, cost, paid = self.runner(system, prompt, schema)
        self.new_calls += 1
        self.store.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(dict(model=MODEL, role=role, tag=tag, prompt=prompt, reply=reply,
                                       paid=paid, est_cost_usd=cost), indent=1), encoding="utf-8")
        os.replace(tmp, path)
        return reply

    def paid_total(self) -> float:
        rows = (json.loads(p.read_text(encoding="utf-8")) for p in self.store.glob("*.json"))
        return sum(r["est_cost_usd"] for r in rows if r["paid"])

    def _run(self, system: str, prompt: str, schema: dict):
        env, paid = child_env()
        cmd = [find_claude(), "-p", "--safe-mode", "--strict-mcp-config", "--tools", "",
               "--model", MODEL, "--effort", "low", "--system-prompt", system,
               "--output-format", "json", "--json-schema", json.dumps(schema),
               "--no-session-persistence"]
        if paid:
            left = API_CAP_USD - self.paid_total()
            if left <= 0.02:
                raise UsageLimit(f"the ${API_CAP_USD:.0f} API cap has been reached")
            cmd += ["--max-budget-usd", f"{min(left, 0.05):.2f}"]
        with tempfile.TemporaryDirectory() as empty:  # no project files in reach
            for attempt in (1, 2):  # calls take 10 to 60 s; a few hang and need a retry
                try:
                    r = subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                                       encoding="utf-8", env=env, cwd=empty, timeout=CALL_TIMEOUT)
                    break
                except subprocess.TimeoutExpired:
                    if attempt == 2:
                        raise LLMError(f"claude -p hung twice for {CALL_TIMEOUT} s") from None
        reply, cost = parse_result(r.stdout, r.returncode, r.stderr)
        return reply, cost, paid
