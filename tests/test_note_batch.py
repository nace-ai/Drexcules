"""Let the controller judge short notes in its next move in a document folder."""

from __future__ import annotations

import asyncio

import pytest

from callosum.abilities.look import scout
from callosum.abilities.look.outline import Allowance
from callosum.decisions import Decision
from callosum.llm.messages import UserMessage
from conftest import say


async def test_plain_matches_are_judged_with_the_move_and_shared_once(make_runtime, tmp_path):
    (tmp_path / "memo.md").write_text("A rehearsal at the theater takes 94 minutes.")
    (tmp_path / "late.txt").write_text("Theater expenses are now consolidated.")
    for n in range(14):
        (tmp_path / f"bill_{n}.pdf").write_bytes(b"%PDF-1.7")

    def rule(name, state):
        if name == "move":
            return {"done": 1.0} if "has just written" in state else {"answer": 1.0}
        return {"yes": 0.95 if f"[{name}] memo.md" in state else 0.0}

    rt, provider, s1, events = make_runtime(rule, lambda *_: say("94 minutes"), scout_budget=3000)
    rt.say("How many minutes does a theater rehearsal take?")
    await asyncio.wait_for(rt.wait_idle(), 5)
    moves = [s for name, s in s1.asked if name == "move"]
    assert len(moves) == 2 and "[note_0]" in moves[0] and "[note_0]" not in moves[1]
    assert all("Theater expenses" not in state for state in moves[1:])
    assert rt.s1.usage.requests == 2
    first = " ".join(m.content for m in provider.requests[0][0] if isinstance(m, UserMessage))
    assert first.count("takes 94 minutes") == 1 and "Theater expenses" not in first
    found = [e for e in events if e["type"] == "look" and e["what"] == "local notes"]
    assert len(found) == 1 and [item["path"] for item in found[0]["shown"]] == ["memo.md"]


@pytest.mark.parametrize("why", ["named", "mixed", "long", "many", "custom", "budget"])
async def test_ordinary_ranking_is_preserved_for_other_shortlists(tmp_path, why):
    (tmp_path / "prices.md").write_text("The enrollment fee.\n" * (130 if why == "long" else 1))
    if why == "mixed":
        (tmp_path / "source.py").write_text("def enrollment():return 42")
    if why == "many":
        for n in range(5):
            (tmp_path / f"note_{n}.txt").write_text("The enrollment fee.")
    batch = []
    allowance = Allowance()
    task = "Find the enrollment fee." if why != "named" else "Read `prices.md` for the enrollment fee."
    result = await scout.scout(
        tmp_path,
        task,
        None,
        allowance=allowance,
        batch_notes=batch,
        pad=int(why == "custom"),
        budget_chars=32 if why == "budget" else 3000,
    )
    assert not batch and result.judged


async def test_duplicate_and_changed_text_is_not_sent_again(tmp_path, make_runtime):
    f = tmp_path / "agenda.txt"
    f.write_text("Policy on annual expenses")
    rt, _, _, _ = make_runtime(lambda *_: {}, lambda *_: say("ok"))
    allowance = Allowance()
    await scout.scout(tmp_path, "Look at annual expenses", None, batch_notes=rt.look.notes, allowance=allowance)
    assert len(rt.look.notes) == 1 and allowance.remaining == 8
    notes = rt.look.notes.copy()
    extra = {}
    assert "annual expenses" in rt.look.note_questions(extra) and list(extra) == ["note_0"]
    f.write_text("Changed")
    rt.look.share_notes(Decision("move", "start", "answer", extra={"note_0": 0.96}))
    assert not rt.inbox and not rt.look.notes and not rt.look.seen.covers("agenda.txt", 1, 1)
    rt.look.notes = notes
    rt.look.seen.add("agenda.txt", 1, 1)
    assert not rt.look.note_questions({})
