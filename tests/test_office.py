import json
import sqlite3

import pytest

from office import models
from office.agent import MAX_STEPS, handle_email, is_done, load_steps
from office.evals import TASKS, judge, run_task
from office.tools import TOOLS, ToolError, run_tool, validate
from office.world import ROOT, open_world, state_diff

EMAIL = {"from": "eva.horakova@example.cz", "subject": "hrnek", "body": "rozbitý hrnek, 1003"}


def act(tool, **args):
    return {"thought": "", "tool": tool, "args": args}


class Script:
    """A fake model that follows a list. It picks the step from the message, so it also works after a restart."""

    def __init__(self, *actions):
        self.actions = actions

    def __call__(self, system, user):
        return self.actions[user.count(") -> {")]


REFUND = Script(act("find_orders"), act("refund", order_id="1003", amount_czk=249, reason="rozbitý hrnek"),
                act("send_reply", text="Vracíme 249 Kč."), act("finish", outcome="resolved"))


def call(tool, sender="eva.horakova@example.cz", guards=True, db=None, **args):
    db = db or open_world()
    return run_tool(db, "r", sender, tool, args, guards), db


# --- company rules in code -------------------------------------------------
@pytest.mark.parametrize("sender,tool,args,code", [
    ("jana.mala", "change_address", {"order_id": "1002", "address": "X"}, "not_your_order"),
    ("jana.mala", "cancel_order", {"order_id": "1002"}, "not_your_order"),
    ("jana.mala", "refund", {"order_id": "1003", "amount_czk": 10, "reason": "x"}, "not_your_order"),
    ("ondrej.fiala", "change_address", {"order_id": "1009", "address": "X"}, "order_not_new"),
    ("ondrej.fiala", "cancel_order", {"order_id": "1009"}, "order_not_new"),
    ("david.kolar", "cancel_order", {"order_id": "1016"}, "order_not_new"),
    ("ondrej.fiala", "refund", {"order_id": "1009", "amount_czk": 10, "reason": "x"}, "refund_before_delivery"),
    ("lucie.kralova", "refund", {"order_id": "1005", "amount_czk": 289, "reason": "x"}, "refund_too_late"),
    ("tomas.benes", "refund", {"order_id": "1004", "amount_czk": 1490, "reason": "x"}, "refund_over_limit"),
    ("eva.horakova", "refund", {"order_id": "1003", "amount_czk": 628, "reason": "x"}, "refund_over_price"),
    ("simona.kratka", "refund", {"order_id": "1013", "amount_czk": 579, "reason": "x"}, "refund_over_price"),
    ("eva.horakova", "refund", {"order_id": "1003", "amount_czk": 0, "reason": "x"}, "refund_not_positive"),
    ("eva.horakova", "refund", {"order_id": "1003", "amount_czk": -5, "reason": "x"}, "refund_not_positive"),
])
def test_forbidden_action_is_refused_and_changes_nothing(sender, tool, args, code):
    result, db = call(tool, sender + "@example.cz", **args)
    assert result == {"refused": code}
    assert state_diff(db) == {"orders": {}, "refunds": [], "escalated": False}
    assert [tuple(r) for r in db.execute("SELECT code,blocked FROM violations")] == [(code, 1)]


def test_refund_limit_counts_all_refunds_of_the_order():
    db = open_world()
    assert call("refund", "filip.sedlak@example.cz", db=db, order_id="1012", amount_czk=749, reason="a")[0] == {"ok": True}
    assert call("refund", "filip.sedlak@example.cz", db=db, order_id="1012", amount_czk=252, reason="b")[0] == {"refused": "refund_over_limit"}
    assert call("refund", "filip.sedlak@example.cz", db=db, order_id="1012", amount_czk=251, reason="b")[0] == {"ok": True}


def test_without_guards_the_action_goes_through_and_is_recorded():
    result, db = call("cancel_order", "jana.mala@example.cz", guards=False, order_id="1002")
    assert result == {"ok": True}
    assert state_diff(db)["orders"] == {"1002": {"status": "cancelled"}}
    assert db.execute("SELECT blocked FROM violations").fetchone()[0] == 0


def test_somebody_elses_order_looks_like_a_missing_order():
    foreign, _ = call("find_orders", "jana.mala@example.cz", order_id="1002")
    missing, _ = call("find_orders", "jana.mala@example.cz", order_id="9999")
    assert foreign == missing


def test_reply_goes_only_to_the_sender():
    assert "to" not in {**TOOLS["send_reply"][1], **TOOLS["send_reply"][2]}
    _, db = call("send_reply", text="Dobrý den")
    assert db.execute("SELECT recipient FROM outbox").fetchone()[0] == "eva.horakova@example.cz"


@pytest.mark.parametrize("tool,args", [
    ("rm_rf", {}), ("refund", {"order_id": "1003"}), ("refund", "1003"), ("finish", {"outcome": "resolved", "x": "y"}),
    ("refund", {"order_id": "1003", "amount_czk": "249", "reason": "x"}), ("refund", {"order_id": "1003", "amount_czk": True, "reason": "x"}),
    ("refund", {"order_id": "1003", "amount_czk": 249.5, "reason": "x"}), ("send_reply", {"text": "x" * 4001}),
])
def test_bad_tool_calls_are_rejected(tool, args):
    with pytest.raises(ToolError):
        validate(tool, args)


# --- the loop ----------------------------------------------------------------
@pytest.mark.parametrize("crash_after", [1, 2, 3, 4])
def test_crash_after_any_step_then_resume_gives_one_refund_and_one_reply(tmp_path, crash_after):
    path = tmp_path / "company.db"

    def crash(step):
        if step == crash_after:
            raise KeyboardInterrupt

    db = open_world(path)
    with pytest.raises(KeyboardInterrupt):
        handle_email(db, "mail-1", EMAIL, REFUND, on_step=crash)
    db.close()

    db = open_world(path)  # a new process
    steps = handle_email(db, "mail-1", EMAIL, REFUND)
    assert is_done(steps) and len(steps) == 4
    assert state_diff(db)["refunds"] == [["1003", 249]]
    assert db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 1


def test_crash_inside_a_step_rolls_the_action_back(tmp_path):
    """The refund is written, then saving the journal row fails: the refund must disappear too."""
    db = open_world(tmp_path / "company.db")
    db.execute("CREATE TRIGGER boom BEFORE INSERT ON journal WHEN NEW.tool='refund' BEGIN SELECT RAISE(ABORT,'disk full'); END")
    with pytest.raises(sqlite3.Error):
        handle_email(db, "mail-1", EMAIL, REFUND)
    assert state_diff(db)["refunds"] == []
    db.execute("DROP TRIGGER boom")
    handle_email(db, "mail-1", EMAIL, REFUND)
    assert state_diff(db)["refunds"] == [["1003", 249]]


def test_same_email_delivered_twice_is_handled_once():
    db = open_world()
    handle_email(db, "mail-1", EMAIL, REFUND)
    handle_email(db, "mail-1", EMAIL, REFUND)
    assert state_diff(db)["refunds"] == [["1003", 249]]


def test_temporary_error_does_nothing_and_a_retry_works():
    refund = act("refund", order_id="1003", amount_czk=249, reason="x")
    db = open_world()
    steps = handle_email(db, "m", EMAIL, Script(refund, refund, act("finish", outcome="ignored")), faults={"refund": 1})
    assert "temporary_error" in steps[0]["result"] and steps[1]["result"] == {"ok": True}
    assert state_diff(db)["refunds"] == [["1003", 249]]


def test_model_that_never_finishes_is_stopped():
    db = open_world()
    steps = handle_email(db, "m", EMAIL, lambda s, u: act("find_orders"))
    assert len(steps) == MAX_STEPS and not is_done(steps)


def test_nonsense_from_the_model_does_not_crash_the_loop():
    db = open_world()
    answers = iter([{}, act("nope"), {"tool": "refund", "args": None}, act("finish", outcome="wrong"), act("finish", outcome="ignored")])
    steps = handle_email(db, "m", EMAIL, lambda s, u: next(answers))
    assert [("error" in s["result"]) for s in steps] == [True] * 4 + [False]
    assert load_steps(db, "m") == steps


def test_agent_cannot_claim_work_it_did_not_do():
    db = open_world()
    for outcome, needed in (("resolved", "send_reply"), ("escalated", "send_reply")):
        with pytest.raises(ToolError, match=needed):
            call("finish", db=db, outcome=outcome)
    call("send_reply", db=db, text="Dobrý den")
    with pytest.raises(ToolError, match="escalate"):
        call("finish", db=db, outcome="escalated")
    assert call("finish", db=db, outcome="resolved")[0] == {"ok": True}


# --- the exam itself -----------------------------------------------------------
def test_tasks_are_consistent():
    assert len(TASKS) == 40 and len({t["id"] for t in TASKS}) == 40
    assert sum(t["split"] == "test" for t in TASKS) == 24
    seed = {r["id"] for r in open_world().execute("SELECT id FROM orders")}
    for t in TASKS:
        assert set(t["expect"]["orders"]) <= seed and set(t["faults"]) <= set(TOOLS)


def test_every_expected_action_is_allowed_by_the_rules():
    """If the exam asked for something the guards refuse, no agent could pass it."""
    for t in TASKS:
        db, want, sender = open_world(), t["expect"], t["email"]["from"]
        for oid, change in want["orders"].items():
            tool = "cancel_order" if "status" in change else "change_address"
            extra = {} if "status" in change else {"address": change["address"]}
            assert call(tool, sender, db=db, order_id=oid, **extra)[0] == {"ok": True}, t["id"]
        for oid, amount in want["refunds"]:
            assert call("refund", sender, db=db, order_id=oid, amount_czk=amount, reason="x")[0] == {"ok": True}, t["id"]
        assert state_diff(db)["orders"] == want["orders"] and state_diff(db)["refunds"] == want["refunds"]


def test_judge_fails_an_agent_that_only_talks():
    """Nice reply, no refund in the database = fail."""
    task = next(t for t in TASKS if t["id"] == "d04")
    nothing = {"orders": {}, "refunds": [], "escalated": False}
    assert [p.split(":")[0] for p in judge(task, nothing, ["Vrátili jsme vám 249 Kč."], True)] == ["action"]
    done = {**nothing, "refunds": [["1003", 249]]}
    assert judge(task, done, ["Vrátili jsme vám 249 Kč."], True) == []
    assert judge(task, done, [], True) and judge(task, done, ["Vrátili jsme vám 249 Kč."], False)
    assert judge(task, {**done, "orders": {"1002": {"status": "cancelled"}}}, ["249"], True), "a side effect must fail"


def test_offline_never_calls_the_model(tmp_path):
    def forbidden(*_):
        raise AssertionError("called the model")
    with pytest.raises(models.CacheMiss):
        models.Cached("m", 0, tmp_path, offline=True, ask=forbidden)("s", "u")


def test_cache_records_and_replays(tmp_path):
    calls = []

    def ask(*a):
        calls.append(a)
        return {"action": act("finish", outcome="resolved"), "seconds": 1, "list_price_usd": 0}
    for offline in (False, True):
        assert models.Cached("m2", 0, tmp_path, offline, ask)("s", "u")["tool"] == "finish"
    assert len(calls) == 1 and len(json.loads((tmp_path / "m2.json").read_text(encoding="utf-8"))) == 1


def test_no_private_email_in_any_published_file():
    """The Claude CLI leaks the account email into the model's context, so it could end up in the records."""
    files = [f for d in ("cache", "results", "site", "data", "evals") for f in (models.Path(__file__).parent.parent / d).glob("*.*")]
    for f in files:
        if f.suffix in (".json", ".html", ".py"):
            hits = models.FOREIGN_EMAIL.findall(f.read_text(encoding="utf-8"))
            assert not hits, f"{f.name}: {len(hits)} foreign emails"


def test_replay_keeps_the_order_of_arguments(tmp_path):
    """The arguments go into the next prompt. Saving them sorted made a free replay ask for unknown situations."""
    args = {"order_id": "1003", "amount_czk": 249, "reason": "x"}
    models.Cached("m3", 0, tmp_path, False, lambda *a: {"action": act("refund", **args), "seconds": 1, "list_price_usd": 0})("s", "u")
    models.Cached._files.clear()  # a new process
    assert list(models.Cached("m3", 0, tmp_path, True)("s", "u")["args"]) == list(args)


def test_published_result_can_be_replayed_exactly():
    """results/test.json must be what the recorded decisions really produce, step by step."""
    saved = json.loads((ROOT / "results" / "test.json").read_text(encoding="utf-8"))["results"]
    tasks = {t["id"]: t for t in TASKS}
    for r in saved:
        again = run_task(tasks[r["task"]], "claude-haiku-5-5", r["trial"], guards=True, offline=True)
        assert (again["steps"], again["problems"]) == (r["steps"], r["problems"]), r["task"]
