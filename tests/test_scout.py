"""System 1 reads the code before System 2's first step."""

from __future__ import annotations

import asyncio

from conftest import say

INVOICE = """class Invoice:
    def __init__(self, lines, discount=0):
        self.lines = lines
        self.discount = discount

    def total(self):
        return sum(price * qty for price, qty in self.lines)
"""
TAX = """from billing.invoice import Invoice


def with_tax(invoice: Invoice, rate: float) -> float:
    return invoice.total() * (1 + rate)
"""
TEST = """from billing.invoice import Invoice


def test_total():
    assert Invoice([(2, 3)]).total() == 6
"""
TASK = "`Invoice.total` ignores the `discount` the invoice was made with. Fix it."


def repo(root):
    (root / "billing").mkdir()
    (root / "billing" / "invoice.py").write_text(INVOICE)
    (root / "billing" / "tax.py").write_text(TAX)
    (root / "tests").mkdir()
    (root / "tests" / "test_invoice.py").write_text(TEST)


def rule(name, state):
    if name == "noul":  # System 1 sees which card holds the code the fix goes in
        return {"yes": 0.95 if "def total" in state and "invoice.py" in state.splitlines()[0] else 0.05}
    return {"done": 0.9} if name == "move" else {"routine": 1.0}


async def test_system2_starts_with_the_code_system1_picked(make_runtime, tmp_path):
    """Where no walk of the project's tree can run (here: code search is off), the search by the request's words
    still reads the code before System 2's first step."""
    repo(tmp_path)
    runtime, provider, _, events = make_runtime(rule, lambda m, c: say("Fixed."), scout_budget=7_000, search=False)
    runtime.say(TASK)
    await asyncio.wait_for(runtime.wait_idle(), 15)
    first = str(provider.requests[0][0][-1].content)
    assert "billing/invoice.py lines" in first and "return sum(price * qty" in first
    assert "with_tax" not in first  # judged, and not shown: System 1 found it beside the point
    scouted = next(e for e in events if e["type"] == "scout")
    assert scouted["shown"][0]["path"] == "billing/invoice.py"


async def test_a_headless_run_searches_the_project_not_its_stdin(tmp_path):
    """Run with stdin on a pipe, as harness or CI runs are: the search must still read the project's files."""
    import os

    from drexcules.abilities.look.scout import scout

    repo(tmp_path)
    read, write = os.pipe()
    saved = os.dup(0)
    os.dup2(read, 0)
    try:
        found = await asyncio.wait_for(scout(tmp_path, TASK, None), 10)
    finally:
        os.dup2(saved, 0)
        for fd in (saved, read, write):
            os.close(fd)
    assert found.chunks and found.chunks[0].path == "billing/invoice.py"


async def test_without_ripgrep_or_git_the_scout_still_reads_the_project(tmp_path, monkeypatch):
    """A task container may have neither ripgrep nor git (Terminal-Bench's have neither): plain grep finds the code."""
    import os
    import shutil

    import drexcules.abilities.look.scout as scout_module

    repo(tmp_path)
    tools = tmp_path.parent / f"{tmp_path.name}-bin"
    tools.mkdir()
    os.symlink(shutil.which("grep"), tools / "grep")
    monkeypatch.setenv("PATH", str(tools))
    monkeypatch.setattr(scout_module, "RG", None)
    found = await asyncio.wait_for(scout_module.scout(tmp_path, TASK, None), 10)
    assert found.chunks and found.chunks[0].path == "billing/invoice.py"


async def test_the_code_scout_is_off_unless_asked_for(make_runtime, tmp_path):
    repo(tmp_path)
    runtime, _, s1, events = make_runtime(rule, lambda m, c: say("Fixed."))
    runtime.say(TASK)
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert not [e for e in events if e["type"] == "scout"] and not [k for k, _ in s1.asked if k == "noul"]


def test_bm25_counts_the_words_names_are_made_of():
    from drexcules.abilities.look.scout import bm25, tokens

    assert tokens("extract_text_tool_calls(ToolCall, HTTPServer)") == [
        "extract",
        "text",
        "tool",
        "call",
        "tool",
        "call",
        "http",
        "server",
    ]
    assert tokens("Where would 2 replies being parsed happen?") == ["repli", "pars"]  # stemmed; no numbers
    about, mentions, other = bm25(
        tokens("recover a tool call"),
        [
            tokens("def recover_tool_call(reply): return tool_call(reply)"),
            tokens("x = 1\n" * 40 + "# a call"),
            tokens("y = 2"),
        ],
    )
    assert about > mentions > other == 0  # a short part about it, over a long one that mentions a word of it once


async def test_a_part_reaches_system1_by_the_words_in_its_names(tmp_path):
    """The request spells a name the part does not hold (`ToolCall`), so no keyword finds the part. The words the
    name is made of are in the part's own name, and BM25 ranks by those: it is among the parts System 1 gets."""
    from drexcules.abilities.look.scout import scout

    (tmp_path / "repair.py").write_text(
        "def build(raw):\n    return ToolCall(raw)\n\n\n"
        "def parse_tool_call(block):\n    return json.loads(block)\n\n\n"
        "def checksum(data):\n    return sum(data) % 255\n"
    )
    found = await asyncio.wait_for(scout(tmp_path, "`ToolCall` is built twice.", None), 10)
    assert [c.name for c in found.pool] == ["def build", "def parse_tool_call"]  # keywords first, then BM25's; no more
    assert found.chunks[0].name == "def build"  # with System 1 away, the fused order stands


def test_ranking_uses_a_short_preview_with_matches_beyond_the_first_lines():
    from drexcules.abilities.look.scout import CARD_CHARS, Term, preview

    terms = [Term("reserve_credit", 2, True)]
    text = "def charge():\n" + "    calculate_fee()\n" * 90 + "    reserve_credit(cents)"
    card = preview(text, terms)
    assert len(card) <= CARD_CHARS and "def charge()" in card
    assert "reserve_credit(cents)" in card and "…" in card
    assert "reserve_credit" in preview("h" * 8000 + "reserve_credit" + "z" * 8000, terms)


async def test_compact_ranking_preserves_source_for_the_generation(tmp_path):
    from drexcules.abilities.look.scout import scout

    code = "def adjust_total():\n" + "    calculate_fee()\n" * 80 + "    return reserve_credit(cents)"
    (tmp_path / "sales.py").write_text(code)
    result = await scout(tmp_path, "fix `reserve_credit` in sales.py", None)
    assert result.chunks[0].text == code


def test_parallel_source_scans_do_not_print_compiler_warnings_or_change_warning_policy():
    import warnings
    from concurrent.futures import ThreadPoolExecutor

    from drexcules.abilities.look.scout import chunks_of

    source = 'def expression():\n    return "\\w+"\n'
    with warnings.catch_warnings(record=True) as emitted:
        warnings.simplefilter("always", SyntaxWarning)
        filters = list(warnings.filters)
        with ThreadPoolExecutor(max_workers=3) as pool:
            scanned = list(pool.map(lambda _: chunks_of("patterns.py", source), range(18)))
        assert all(c[0].name == "def expression" for c in scanned)
        assert not emitted
        assert warnings.filters == filters
        warnings.warn("outside Drexcules", SyntaxWarning, stacklevel=1)
        assert len(emitted) == 1


def test_strict_warning_mode_does_not_hide_valid_definitions():
    import warnings

    from drexcules.abilities.finish.gate import problem
    from drexcules.abilities.look.scout import chunks_of

    with warnings.catch_warnings():
        warnings.simplefilter("error", SyntaxWarning)
        source = 'def regex():\n    return "\\d+"\n'
        assert chunks_of("a.py", source)[0].name == "def regex"
        assert problem(source, ".py") is None
        assert "line 1" in problem("def bad(:\n", ".py")
