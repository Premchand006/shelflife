"""Runs one player in its own process. `score.py` starts this; you do not need to.

Cases arrive one per line, in date order, and each must be answered before the next is sent.
That matters: a later case's history contains the answer to an earlier one.

The guard below stops accidents and simple cheating. It is not a security boundary. On GitHub the
player also runs in a container with no network and none of the project's files.
"""
import json
import os
import sys
import types


def guard(allowed):
    """Refuse files outside Python itself, network use and new processes."""
    blocked = ("socket.", "subprocess.", "os.", "ctypes.", "shutil.", "winreg.", "_winapi.", "signal.", "pty.")
    harmless = ("os.listdir", "os.scandir", "os.walk", "os.fwalk")  # names only; importing needs them
    roots = tuple(os.path.realpath(p) + os.sep for p in {sys.base_prefix, sys.prefix, *allowed})
    writing = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
    real, busy = os.path.realpath, []

    def hook(event, args):
        if event.startswith(blocked) and event not in harmless:
            raise PermissionError(f"players may not use {event}")
        if event == "open" and not busy:
            path, _, flags = args
            busy.append(1)
            try:
                if isinstance(path, int) or (flags or 0) & writing or not real(os.fsdecode(path)).startswith(roots):
                    raise PermissionError("players may not open files")
            finally:
                busy.pop()
    sys.addaudithook(hook)


def main(path):
    answers = os.fdopen(os.dup(1), "w", encoding="utf-8")
    quiet = os.open(os.devnull, os.O_WRONLY)
    os.dup2(quiet, 1)  # a player may print; only this file may answer
    cases = sys.stdin
    sys.stdin = None
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
    with open(path, encoding="utf-8") as f:
        source = f.read()

    def reply(value):
        answers.write(json.dumps(value) + "\n")
        answers.flush()

    guard([])
    try:
        player = sys.modules["player"] = types.ModuleType("player")  # dataclasses look it up there
        exec(compile(source, "player.py", "exec"), player.__dict__)
        decide = player.decide
        reply("ready")
        for line in cases:
            answer = decide(**json.loads(line))
            if type(answer) is not bool:
                raise TypeError(f"decide() must return True or False, not {type(answer).__name__}")
            reply(answer)
    except BaseException as exc:
        reply({"error": f"{type(exc).__name__}: {exc}"[:300]})


if __name__ == "__main__":
    main(sys.argv[1])
