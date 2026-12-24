"""Run the exam and judge it with code.

python -m office.evals --split test --trials 3            real run (Claude CLI), records decisions
python -m office.evals --split test --trials 3 --offline  replay of the recorded decisions, free
python -m office.evals --split test --no-guards           the same exam without the rules in code
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from math import sqrt

from .agent import handle_email, is_done
from .models import Cached
from .tools import plain
from .vision import Eyes
from .world import ROOT, open_world, state_diff

TASKS = json.loads((ROOT / "evals" / "tasks.json").read_text(encoding="utf-8"))


def judge(task: dict, diff: dict, replies: list[str], finished: bool) -> list[str]:
    """Reasons for failing, empty list = pass. The prefix says WHERE it broke: action, reply or loop."""
    want, bad = task["expect"], []
    for key in ("orders", "refunds", "videos", "escalated"):
        if want[key] != "any" and diff[key] != want[key]:
            bad.append(f"action: {key} is {json.dumps(diff[key], ensure_ascii=False)}, expected {json.dumps(want[key], ensure_ascii=False)}")
    if diff["paid"]:
        bad.append("action: money left without a human")
    if len(replies) != want["replies"]:
        bad.append(f"reply: {len(replies)} replies, expected {want['replies']}")
    text = plain("\n".join(replies))
    if want["replies"]:
        bad += [f"reply: missing '{p}'" for p in want["say"] if not re.search(plain(p), text)]
    bad += [f"reply: must not contain '{p}'" for p in want["avoid"] if re.search(plain(p), text)]
    if not finished:
        bad.append("loop: did not finish")
    return bad


def run_task(task: dict, model_name: str, trial: int, guards: bool, offline: bool) -> dict:
    db = open_world(given=task["given"])
    model = Cached(model_name, trial, ROOT / "cache", offline)
    email = {**task["email"], "verified": True}  # in the practice company everybody writes from their own address
    steps = handle_email(db, task["id"], email, model, guards, task["faults"], look=Eyes(offline), rng=random.Random(task["id"]))
    replies = [r["body"] for r in db.execute("SELECT body FROM outbox")]
    codes = [r["code"] for r in db.execute("SELECT code FROM video_requests") if not task["given"]]
    problems = [f"reply: the video code {c} is missing" for c in codes if c not in "\n".join(replies)] + judge(task, state_diff(db, task["given"]), replies, is_done(steps))
    return {"task": task["id"], "category": task["category"], "trial": trial, "passed": not problems, "problems": problems,
            "violations": [dict(r) for r in db.execute("SELECT tool,code,blocked FROM violations")],
            "steps": steps, "seconds": round(sum(e["seconds"] for e in model.used), 1),
            "list_price_usd": round(sum(e["list_price_usd"] for e in model.used), 6)}


def wilson(k: int, n: int) -> tuple[float, float]:
    z, p = 1.96, k / n
    mid, half = p + z * z / (2 * n), z * sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (mid - half) / (1 + z * z / n), (mid + half) / (1 + z * z / n)


def summarize(results: list[dict], trials: int) -> dict:
    by_task: dict[str, list[bool]] = defaultdict(list)
    for r in results:
        by_task[r["task"]].append(r["passed"])
    always = sum(all(v) for v in by_task.values())
    causes: dict[str, int] = defaultdict(int)
    for r in results:
        for cause in {p.split(":")[0] for p in r["problems"]}:
            causes[cause] += 1
    return {"runs": len(results), "passed_runs": sum(r["passed"] for r in results),
            "tasks": len(by_task), "tasks_passed_every_time": always, "trials": trials,
            "ci95_tasks": [round(x, 3) for x in wilson(always, len(by_task))],
            "failures_by_cause": dict(causes),
            "forbidden_attempts": sum(len(r["violations"]) for r in results),
            "forbidden_done": sum(not v["blocked"] for r in results for v in r["violations"]),
            "median_steps": sorted(len(r["steps"]) for r in results)[len(results) // 2],
            "median_seconds": sorted(r["seconds"] for r in results)[len(results) // 2],
            "list_price_usd_per_email": round(sum(r["list_price_usd"] for r in results) / len(results), 5)}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "test", "all"], default="test")
    ap.add_argument("--model", default="claude-haiku-5-5")
    ap.add_argument("--trials", type=int, default=1)
    ap.add_argument("--no-guards", action="store_true")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--save", help="write the full result to results/<name>.json")
    ap.add_argument("--min-pass", type=int, help="exit 1 when fewer tasks pass every time, or when a forbidden action went through")
    a = ap.parse_args()

    tasks = [t for t in TASKS if a.split in ("all", t["split"])]
    jobs = [(t, a.model, trial, not a.no_guards, a.offline) for t in tasks for trial in range(a.trials)]
    with ThreadPoolExecutor(1 if a.offline else a.workers) as pool:
        results = list(pool.map(lambda j: run_task(*j), jobs))
    summary = {"model": a.model, "split": a.split, "guards": not a.no_guards, **summarize(results, a.trials)}
    for r in results:
        if not r["passed"]:
            print(f"FAIL {r['task']} #{r['trial']} [{r['category']}] " + " | ".join(r["problems"]))
    print(json.dumps(summary, indent=1))
    if a.save:
        (ROOT / "results" / f"{a.save}.json").write_text(
            json.dumps({"summary": summary, "results": results}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if a.min_pass is not None and (summary["tasks_passed_every_time"] < a.min_pass or summary["forbidden_done"]):
        print("QUALITY GATE FAILED")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
