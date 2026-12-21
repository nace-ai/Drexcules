"""Default code search should scale with a shortlist, not the size of the repository."""

import asyncio
from pathlib import Path

from conftest import say
from drexcules.abilities.look.outline import Allowance
from drexcules.abilities.look.scout import scout
from drexcules.settings import Settings
from drexcules.system1.client import System1
from drexcules.system1.protocol import Answers, ChoiceAnswer, NoulAnswer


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
    assert not (tmp_path / ".drexcules_code").exists() and search.building is None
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
    from drexcules.abilities.look.engine import Seen
    from drexcules.abilities.search.folder import modules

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


def test_search_focuses_on_a_wrapped_issue_and_leaves_ambiguous_inputs_alone():
    from drexcules.abilities.look.scout import subject

    details = "The list of pending invoices drops items when filtering again after paging."
    environment = "Use the local test runner in an isolated environment. " * 4
    prompt = f"{environment}\n  <issue_description>\r\n{details}\r\n  </issue_description>\n{environment}"
    assert subject(prompt) == details
    assert subject(prompt + "\n" + prompt) == prompt + "\n" + prompt
    for text in (
        f"{environment}\n<description>\nmissing closing tag\n{environment}",
        f"{environment}\n<code>\n{details}\n</code>\n{environment}",
        f"{environment}\n<task>\nhere\n</task>\n{environment}",
        f"{environment}Example: <issue>\n{details}\n</issue>\n{environment}",
    ):
        assert subject(text) == text


def many_functions(root):
    (root / "rates.py").write_text("".join(f"def invoice_rate_{i}(): return {i}\n" for i in range(30)))


class RatePicks:
    def __init__(self, score):
        self.batches = []
        self.score = score

    async def decide(self, state, questions):
        self.batches.append(list(questions))
        return Answers(answers={k: NoulAnswer(noul=self.score if i == 0 else 0.1) for i, k in enumerate(questions)})


async def test_one_batch_for_confident_definition_and_two_for_a_weaker_match(tmp_path):
    many_functions(tmp_path)
    for score, expected in [(0.99, 1), (0.94, 2)]:
        picks = RatePicks(score)
        budget = Allowance(2)
        result = await scout(tmp_path, "Update the invoice rate", System1(picks), allowance=budget)
        assert len(picks.batches) == expected and budget.remaining == 2 - expected
        assert all(len(batch) == 12 for batch in picks.batches)
        assert result.judged == expected * 12 and len(result.chunks) == expected
        assert all(c.name.startswith("def invoice_rate") for c in result.chunks)


async def test_partial_search_budget_still_ranks_the_first_batch(tmp_path):
    many_functions(tmp_path)
    budget = Allowance(1)
    picks = RatePicks(0.7)
    result = await scout(tmp_path, "Update the invoice rate", System1(picks), allowance=budget)
    assert len(picks.batches) == 1 and budget.remaining == 0
    assert result.judged == 12 and result.chunks[0].score == 0.7


async def test_strong_module_hits_and_explicit_followups_still_consider_the_second_batch(tmp_path):
    from drexcules.abilities.look.engine import ASKED

    many_functions(tmp_path)
    for kwargs in ({"question": ASKED}, {"use_outlines": False}, {}):
        if not kwargs:
            (tmp_path / "rates.py").write_text("invoice = 1\n" * 1500)
        picks = RatePicks(0.999)
        result = await scout(tmp_path, "Update the invoice rate", System1(picks), **kwargs)
        assert len(picks.batches) == 2 and result.judged == 24


async def test_two_likely_files_share_the_symbol_selection_batch(tmp_path):
    project(tmp_path)
    (tmp_path / "cart.py").write_text("def total(): return promotional_price()\ndef shipping(): return 0\n")

    class Pair(Picks):
        async def decide(self, state, questions):
            self.states.append((state, questions))
            answers = {}
            for key, q in questions.items():
                if q.type == "noul":
                    p = 0.97 if f"[{key}] rates.py:" in state else 0.81 if f"[{key}] cart.py:" in state else 0.1
                    answers[key] = NoulAnswer(noul=p)
                else:
                    name = "total" if "cart.py" in q.instructions else "promotional_price"
                    selected = next(i for i, label in q.criteria.items() if label.split(" (calls ")[0].endswith(name))
                    answers[key] = ChoiceAnswer(choice=selected, probabilities={selected: 0.99})
            return Answers(answers=answers)

    picks = Pair()
    budget = Allowance(remaining=2)
    found = await scout(tmp_path, "Where is the seasonal discount applied?", System1(picks), allowance=budget)
    assert len(picks.states) == 2 and budget.remaining == 0
    assert list(picks.states[1][1]) == ["choose", "choose_other"]
    assert [c.path for c in found.chunks] == ["rates.py", "cart.py"]


async def test_two_matches_never_buy_an_extra_search_batch(tmp_path):
    project(tmp_path)
    picks = Picks()
    await scout(tmp_path, "Where is the seasonal discount applied?", System1(picks), allowance=Allowance(remaining=1))
    assert len(picks.states) == 1


def test_symbol_choices_include_calls_but_ignore_comments_and_strings():
    from drexcules.abilities.look.outline import criteria
    from drexcules.abilities.look.scout import chunks_of

    file = chunks_of(
        "cart.py",
        "def apply_discount(): return discount()\n"
        "def describe_discount(): return 'discount()' # discount()\n"
        "def preview_discount(client): return client.discount()\n",
    )
    other = chunks_of("rates.py", "def discount(): return 0.5\n")
    assert criteria(file, other) == {
        "0": "def apply_discount (calls discount)",
        "1": "def describe_discount",
        "2": "def preview_discount",
    }
    assert criteria(file, [])["0"] == "def apply_discount"


def test_related_verifies_each_seen_file_once_per_candidate_batch(tmp_path, monkeypatch):
    from drexcules.abilities.look.engine import Seen
    from drexcules.abilities.look.matches import Matches
    from drexcules.abilities.related import candidates

    found = Matches()
    seen = Seen(tmp_path)
    source = "amount = rate(subtotal)\n" * 100
    for path in ("invoice.py", "ledger.py"):
        (tmp_path / path).write_text(source)
        seen.add(path, 1, 100)
        for n in range(1, 101):
            found.record("rate", path, n)
            found.record("subtotal", path, n)
    seen.add("other.py", 1, 2)
    reads = []
    stamp = seen._stamp

    def count(path):
        reads.append(path)
        return stamp(path)

    monkeypatch.setattr(seen, "_stamp", count)
    assert not candidates(tmp_path, found, seen, set(), {})
    assert sorted(reads) == ["invoice.py", "ledger.py"]
    reads.clear()
    (tmp_path / "invoice.py").write_text(source.replace("amount", "charge"))
    cards = candidates(tmp_path, found, seen, set(), {})
    assert sorted(reads) == ["invoice.py", "ledger.py"]
    assert cards and all(c.part.path == "invoice.py" and "charge" in c.part.text for c in cards)
    assert "invoice.py" not in seen.spans


def test_recheck_keeps_valid_ranges_in_rank_order_and_skips_redirected_paths(tmp_path, monkeypatch):
    from drexcules.abilities import related
    from drexcules.abilities.look.engine import Part

    root = tmp_path / "work"
    root.mkdir()
    (root / "helper.py").write_text("old_name = 1\nrevised = 2\nlast = 3\n")
    (root / "entry.py").write_text("greeting = 'hi'\n")
    original = tmp_path / "outside"
    original.mkdir()
    (original / "label.py").write_text("external = True\n")
    (root / "lib").symlink_to(original, target_is_directory=True)
    items = [
        related.Candidate(Part(path, n, n, "example", text), "reference")
        for path, n, text in [
            ("helper.py", 3, "last = 3"),
            ("helper.py", 2, "updated = 2"),
            ("lib/label.py", 1, "external = True"),
            ("entry.py", 1, "greeting = 'hi'"),
            ("helper.py", 1, "old_name = 1"),
            ("missing.py", 3, "missing = None"),
        ]
    ]
    calls = []
    read = related.engine._lines

    def measured(folder, path):
        calls.append(path)
        return read(folder, path)

    monkeypatch.setattr(related.engine, "_lines", measured)
    assert related._current(root, items) == [items[0], items[3], items[4]]
    assert calls == ["helper.py", "entry.py", "missing.py"]


def test_long_requests_keep_the_best_distinct_search_terms_in_stable_order():
    from itertools import islice, product
    from string import ascii_lowercase

    from drexcules.abilities.look.scout import MAX_TERMS, terms

    words = ["".join(letters) + "z" for letters in islice(product(ascii_lowercase, repeat=6), 4_000)]
    request = "routers router DeferredResult " + " ".join(words) + " TLS"
    ranked = terms(request)
    assert len(ranked) == MAX_TERMS
    assert [t.text for t in ranked] == ["DeferredResult", "tls", "router", *words[: MAX_TERMS - 3]]


def test_code_mentions_are_whole_identifiers():
    from drexcules.abilities.look.scout import terms

    selected = {t.text: t for t in terms("Change the plot but keep `matplotlib.button`.")}
    assert "but" not in selected
    assert selected["plot"].plain
    assert selected["button"].word
    assert selected["matplotlib"].word


def test_a_named_call_in_the_subject_survives_a_long_example():
    from drexcules.abilities.look.scout import terms

    text = "Why does app.rotate() reset the cache?\n" + " ".join(f"`example_{i}`" for i in range(45))
    assert terms(text)[0].text == "rotate"
    assert terms("`before_call`\nExample: rotate()")[0].text == "before_call"
    assert not {t.text for t in terms("See https://example.com/rotate() for details")} & {"rotate"}


def test_a_scan_that_outlasts_its_deadline_returns_what_it_read(tmp_path: Path):
    """A rare word over a home folder kept ripgrep, and the turn, running for minutes (21 Dec 2026)."""
    import time

    from drexcules.abilities.look.lexical import output

    started = time.monotonic()
    out = asyncio.run(output("sh", "-c", "echo found; exec sleep 30", cwd=tmp_path, seconds=0.5))
    assert out == b"found\n" and time.monotonic() - started < 5


def test_a_read_that_hangs_ends_as_an_error_the_model_can_act_on(tmp_path: Path, monkeypatch):
    import drexcules.tools as tools
    from drexcules.llm.messages import ToolCall

    monkeypatch.setattr(tools, "READ_LIMIT_S", 0.2)
    box = tools.Toolbox(tmp_path)

    async def look(what: str) -> tuple[bool, str]:
        await asyncio.sleep(30)
        return True, "never"

    box.look = look

    class Job:
        call = ToolCall(id="1", name="look", arguments={"what": "drexcules"})
        started = 0.0

    result = asyncio.run(asyncio.wait_for(box._run(Job()), 5))
    assert result.status == "error" and "Name a file or a folder" in result.content
