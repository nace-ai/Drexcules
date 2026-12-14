"""Default code search should scale with a shortlist, not the size of the repository."""

import asyncio
from pathlib import Path

from callosum.abilities.look.outline import Allowance
from callosum.abilities.look.scout import scout
from callosum.settings import Settings
from callosum.system1.client import System1
from callosum.system1.protocol import Answers, ChoiceAnswer, NoulAnswer
from conftest import say


class Picks:
    def __init__(self):
        self.states = []

    async def decide(self, state, questions):
        self.states.append((state, questions))
        assert 1 <= len(questions) <= 16
        answers = {}
        for k, q in questions.items():
            if q.type == "noul":
                answers[k] = NoulAnswer(noul=0.98 if f"[{k}] rates.py:" in state else 0.1)
            else:
                key = next(i for i, label in q.criteria.items() if label.endswith("promotional_price"))
                answers[k] = ChoiceAnswer(choice=key, probabilities={key: 0.99})
        return Answers(answers=answers)


def project(root: Path):
    for i in range(8):
        (root / f"sales{i}.py").write_text(f"def billing_{i}(): return 'billing'\n")
    (root / "rates.py").write_text("def regular(): return 10\ndef promotional_price(): return 7\n")


async def test_locate_uses_two_compact_batches_with_no_lexical_overlap(tmp_path):
    project(tmp_path)
    picks = Picks()
    found = await scout(tmp_path, "Where is the seasonal discount applied?", System1(picks))
    assert found.method == "symbols"
    assert found.chunks[0].path == "rates.py"
    assert "return 7" in found.chunks[0].text
    assert len(picks.states) == 2 and all("return 7" not in state for state, _ in picks.states)


async def test_uncertain_default_search_has_one_shared_allowance_even_in_parallel(make_runtime, tmp_path):
    assert not Settings().walk
    (tmp_path / ".git").mkdir()
    for i in range(120):
        (tmp_path / f"sales{i:03d}.py").write_text(f"def sales_{i}(): return 'discount {i}'\n")
    runtime, _, _, events = make_runtime(lambda name, state: {"yes": 0.6}, lambda m, c: say("ok"), walk=Settings().walk)
    search = runtime.search
    await search.open()
    await asyncio.gather(*(search.looked(f"Compute a discount in sales {i}", None, 1500) for i in range(12)))
    assert not (tmp_path / ".callosum_code").exists() and search.building is None
    assert 0 < runtime.s1.usage.asks <= Allowance().remaining
    assert search.allowance.remaining == 0
    assert not any(e["type"] == "search_trace" for e in events)
    total = runtime.s1.usage.asks
    out = await search.looked("calculate a discount", None, 1000)
    assert out.parts and runtime.s1.usage.asks == total and out.unsure
    search.new_request()
    assert search.allowance.remaining == Allowance().remaining


async def test_single_file_scope_does_not_expand_to_the_project(make_runtime, tmp_path):
    project(tmp_path)
    runtime, _, _, _ = make_runtime(lambda name, state: {"yes": 0.99}, lambda m, c: say("ok"))
    await runtime.search.open()
    out = await runtime.search.looked("Where is billing calculated?", "rates.py", 1000)
    assert {p.path for p in out.parts} == {"rates.py"}
    assert out.parts[0].text


async def test_exhaustion_does_not_trigger_a_second_scout(tmp_path):
    project(tmp_path)
    budget = Allowance(0)
    picks = Picks()
    found = await scout(tmp_path, "Where is billing done?", System1(picks), allowance=budget)
    assert not picks.states and found.chunks
    assert found.chunks[0].score <= 0.5


async def test_scout_never_opens_an_aliased_private_file(tmp_path):
    (tmp_path / "vault.pem").write_text("def billing_secret(): return True\n")
    (tmp_path / "harmless.py").symlink_to(tmp_path / "vault.pem")
    for name in ["harmless.py", "vault.pem", "../vault.pem"]:
        result = await scout(tmp_path, "where is billing_secret?", None, within=name)
        assert not result.pool


async def test_search_opens_the_remaining_modules_in_one_named_directory(make_runtime, tmp_path):
    import subprocess

    folder = tmp_path / "billing"
    folder.mkdir()
    await asyncio.to_thread(subprocess.run, ["git", "init", "-q", tmp_path], check=True)
    (tmp_path / ".gitignore").write_text("billing/generated.py\n")
    (tmp_path / "decoy.py").write_text("outside = True")
    for n in ("rates", "charges", "invoices", "generated", ".hidden"):
        (folder / f"{n}.py").write_text("def " + n.strip(".") + "():\n    pass\n")
    (folder / "linked.py").symlink_to(tmp_path / "decoy.py")
    (folder / "input.csv").write_text("personal record")
    runtime, _, _, events = make_runtime(lambda *_: {"yes": 1}, lambda *_: say("ok"), walk=False)
    await runtime.search.open()
    seen = runtime.look.seen
    seen.add("billing/rates.py", 1, 2)
    text = await runtime.search.asked("Fix the amount owed in `billing/`.")
    assert "def invoices()" in text and "def charges()" in text
    for forbidden in ["def rates()", "outside", "hidden", "generated", "linked", "personal record"]:
        assert forbidden not in text
    assert seen.covers("billing/charges.py", 1, 2)
    assert runtime.s1.usage.asks == 0 and runtime.search.allowance.remaining == Allowance().remaining
    event = next(e for e in events if e.get("type") == "search")
    assert event["method"] == "folder" and event["asks"] == 0


def test_folder_shortcut_declines_large_ambiguous_or_external_scopes(tmp_path):
    from callosum.abilities.look.engine import Seen
    from callosum.abilities.search.folder import modules

    project = tmp_path / "project"
    folder = project / "lib"
    folder.mkdir(parents=True)
    (project / "tests").mkdir()
    seen = Seen(project)
    for n in ("rates", "invoices"):
        (folder / f"{n}.py").write_text("def " + n + "():\n    pass\n")
    assert modules(project, f"Diagnose `{folder}/`.", seen, 2000) is not None
    assert modules(project, "Fix the module in lib/ and tests/.", seen, 2000) is None
    assert modules(project, "Fix a library", seen, 2000) is None
    assert modules(project, f"Look under `{tmp_path}/`", seen, 2000) is None
    # Both files together must fit in the same allowance as a normal lookup.
    assert modules(project, "Fix a library in lib/", seen, 140) is None
    assert not seen.spans
    (folder / "more.py").write_bytes(b"x\x00y")
    assert modules(project, "Fix lib/", seen, 2000) is None
    (folder / "more.py").unlink()
    for n in range(20):
        (folder / f"many{n}.py").write_text("print(42)")
    assert modules(project, "Fix lib/", seen, 6000) is None
