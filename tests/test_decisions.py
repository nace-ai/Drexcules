"""The move tree is one batched request, with unconditional leaf confidence at the policy boundary."""

import pytest

from drexcules.decisions import MOVE_GROUPS, MOVES, move_answer, move_questions
from drexcules.system1.protocol import ChoiceAnswer


def answer(**probs):
    return ChoiceAnswer(choice=max(probs, key=probs.get), probabilities=probs)


def test_tree_covers_every_move_once_and_prunes_unavailable_actions():
    leaves = [m for moves in MOVE_GROUPS.values() for m in moves]
    assert len(leaves) == len(set(leaves)) and set(leaves) == set(MOVES)
    questions = move_questions(list(MOVES))
    assert set(questions) == {"move_group", *(f"move_{g}" for g in MOVE_GROUPS)}
    assert all(2 <= len(q.criteria) <= 4 for q in questions.values())
    questions = move_questions(["edit", "run", "search"])
    assert set(questions) == {"move_group", "move_work"}
    assert set(questions["move_group"].criteria) == {"gather", "work"}
    assert set(questions["move_work"].criteria) == {"edit", "run"}
    assert "check" not in questions["move_group"].criteria["work"].split("available actions:")[1]
    assert "public web" not in questions["move_group"].criteria["gather"]
    assert "public facts" in questions["move_group"].criteria["work"]
    web = move_questions(["web", "answer"])["move_group"].criteria["gather"]
    assert "public web" in web and "local" not in web
    documents = move_questions(["documents", "answer"])["move_group"].criteria["gather"]
    assert "documents" in documents and "code" not in documents and "web" not in documents


def test_conditional_confidence_does_not_bypass_stopping_gate():
    result = move_answer(
        {
            "move_group": answer(**{"work": 0.7, "yield": 0.3}),
            "move_work": answer(edit=0.5, run=0.5),
            "move_yield": answer(wait=0.1, done=0.9),
        },
        ["edit", "run", "wait", "done"],
    )
    assert result.probabilities == pytest.approx({"edit": 0.35, "run": 0.35, "wait": 0.03, "done": 0.27})
    assert result.choice == "edit"


def test_partial_distributions_do_not_inflate_confidence():
    result = move_answer(
        {"move_group": answer(**{"yield": 0.3}), "move_yield": answer(done=0.4)},
        ["edit", "wait", "done"],
    )
    assert result.probabilities == {"edit": 0.0, "wait": 0.0, "done": 0.12}


def test_singletons_need_no_question_and_have_unit_conditional_probability():
    assert move_questions(["done"]) == {}
    assert move_answer({}, ["done"]).probabilities == {"done": 1}
    assert set(move_questions(["edit", "run"])) == {"move_work"}
    assert move_answer({"move_work": answer(edit=0.8, run=0.2)}, ["edit", "run"]).choice == "edit"
    assert move_answer({"move_group": answer(gather=0.8, work=0.2)}, ["search", "edit"]).probabilities == {
        "search": 0.8,
        "edit": 0.2,
    }


@pytest.mark.parametrize(
    "bad",
    [
        None,
        answer(unknown=1),
        answer(edit=-1, run=2),
        answer(edit=0, run=0),
        answer(edit=float("nan")),
        answer(edit=0.9, run=0.9),
    ],
)
def test_incomplete_or_invalid_tree_uses_runtime_fallback(bad):
    answers = {"move_group": answer(work=0.9, gather=0.1)}
    if bad is not None:
        answers["move_work"] = bad
    assert move_answer(answers, ["edit", "run", "search"]) is None


async def test_runtime_batches_tree_and_extra_questions_and_records_path(make_runtime):
    rt, _, _, events = make_runtime(
        lambda name, _: {"edit": 0.8, "run": 0.2} if name == "move" else {"met": 1}, lambda *_: None
    )
    from drexcules.decisions import question

    decision = await rt.decide(
        "move", ["edit", "run"], "run", "ready", "step 0", extra={"finish": question("finish")}, threshold=0
    )
    assert decision.action == "edit"
    assert decision.extra["path"] == "work → edit"
    assert decision.extra["finish"]
    assert rt.s1.usage.asks == 1
    assert events[-1]["extra"]["path"] == "work → edit"
    await rt.close()


async def test_topic_switch_keeps_history_out_of_the_current_step(make_runtime):
    from conftest import say

    rt, _, s1, _ = make_runtime(lambda *_: {"answer": 1}, lambda *_: say("The plugin is in forecast.py."))
    rt.say("Where is the local plugin?")
    await rt.wait_idle()
    rt.say("What is the current temperature in Toronto?")
    await rt.wait_idle()
    first = next(state for kind, state in s1.asked if kind == "move" and "Toronto" in state)
    history, now = first.split("\nNOW\n")
    assert "forecast.py" in history and "forecast.py" not in now


async def test_early_moves_shorten_evidence_only_until_stopping_is_possible(make_runtime):
    rt, _, s1, _ = make_runtime(lambda *_: {"edit": 1.0}, lambda *_: None)
    rt.timeline.add("user", "first request " + "z" * 2800 + " last requirement")
    for i in range(20):
        rt.timeline.add("result", f"evidence-{i:02d} " + "x" * 200)
    rt.timeline.add("user", "use the other runner", "steer")
    rt.timeline.add("result", "current answer")
    for moves in (["edit", "run"], ["edit", "run", "done"]):
        await rt.decide("move", moves, "edit", "next?", "step")
    rt.documents.fresh = "the index build finished"
    await rt.decide("move", ["edit", "run", "documents"], "edit", "next?", "step")
    early, final, indexed = (state for name, state in s1.asked if name == "move")
    assert indexed == final
    assert "z" * 2800 in early and "last requirement" in early
    assert early.count("use the other runner") == 1 and "USER message 2 above" in early
    assert early.index("USER message 2 above") < early.index("current answer")
    assert "evidence-00" not in early and "evidence-00" in final
    assert "evidence-19 " + "x" * 200 in early
    assert len(rt.timeline.entries) == 23
    await rt.close()
