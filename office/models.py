"""Where decisions come from: Claude (through the Claude Code CLI) or a recorded cache."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from .agent import ACTION_SCHEMA


# The CLI silently adds the account email and the real date of this computer to every call and has no switch for it.
# Found on dev tasks: the agent took that email for the customer's account and refused to help.
NOTE = ("\n\nThe session may also show an account email and a date that belong to the computer you run on. "
        "They have nothing to do with this job: ignore them and never mention them.")
FOREIGN_EMAIL = re.compile(r"[\w.+-]+@(?!example\.cz\b)[\w-]+\.\w+")


class CacheMiss(RuntimeError):
    """Offline run, but this exact situation was never recorded (a prompt, tool or task changed)."""


class ModelError(RuntimeError):
    pass


def claude_exe() -> str:
    exe = shutil.which("claude")
    if not exe:
        raise ModelError("the 'claude' command is not installed")
    if exe.lower().endswith(".cmd"):  # Windows npm wrapper: cmd.exe cuts arguments at the first new line
        exe = str(Path(exe).parent / "node_modules/@anthropic-ai/claude-code/bin/claude.exe")
    return exe


def ask_claude(model: str, system: str, user: str) -> dict:
    """One decision. No built-in tools, no user settings, no memory. See NOTE for the one thing we cannot remove."""
    env = {k: v for k, v in os.environ.items() if k != "ELECTRON_RUN_AS_NODE"}
    with tempfile.TemporaryDirectory() as empty:
        out = subprocess.run(
            [claude_exe(), "-p", "--model", model, "--safe-mode", "--tools", "", "--no-session-persistence",
             "--system-prompt", system + NOTE, "--json-schema", json.dumps(ACTION_SCHEMA), "--output-format", "json"],
            input=user, cwd=empty, env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=180)
    try:
        data = json.loads(out.stdout)
    except json.JSONDecodeError as e:
        raise ModelError(f"claude returned no JSON: {(out.stderr or out.stdout)[-300:]}") from e
    action = data.get("structured_output")
    if data.get("is_error") or not isinstance(action, dict):
        raise ModelError(f"claude failed: {str(data.get('result'))[:300]}")
    if FOREIGN_EMAIL.search(json.dumps(action, ensure_ascii=False)):
        raise ModelError("the answer contains an email from outside the practice company, not saving it")
    return {"action": action, "seconds": round(data.get("duration_ms", 0) / 1000, 2),
            "list_price_usd": data.get("total_cost_usd", 0)}


class Cached:
    """Records every decision under a hash of everything the model saw. Same situation -> same answer, for free."""

    _lock = threading.Lock()
    _files: dict[Path, dict] = {}

    def __init__(self, model: str, trial: int, root: Path, offline: bool, ask=ask_claude):
        self.model, self.trial, self.offline, self.ask = model, trial, offline, ask
        self.path = root / f"{model}.json"
        self.used: list[dict] = []
        with self._lock:
            if self.path not in self._files:
                self._files[self.path] = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
            self.store = self._files[self.path]

    def __call__(self, system: str, user: str) -> dict:
        key = hashlib.sha256(json.dumps([self.model, self.trial, system + NOTE, user]).encode()).hexdigest()[:20]
        entry = self.store.get(key)
        if entry is None:
            if self.offline:
                raise CacheMiss(f"{self.model} trial {self.trial}: situation {key} is not recorded")
            try:
                entry = self.ask(self.model, system, user)
            except (ModelError, subprocess.TimeoutExpired):
                entry = self.ask(self.model, system, user)  # one retry, then the run fails loudly
            with self._lock:
                self.store[key] = entry
                tmp = self.path.with_suffix(".tmp")
                self.path.parent.mkdir(parents=True, exist_ok=True)
                # never sort the keys: the order of a tool's arguments is part of the next prompt, so it is part of the hash
                tmp.write_text(json.dumps(self.store, ensure_ascii=False, indent=0), encoding="utf-8")
                tmp.replace(self.path)
        self.used.append(entry)
        return entry["action"]
