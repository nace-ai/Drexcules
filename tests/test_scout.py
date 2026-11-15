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
    repo(tmp_path)
    runtime, provider, _, events = make_runtime(rule, lambda m, c: say("Fixed."), scout_budget=7_000)
    runtime.say(TASK)
    await asyncio.wait_for(runtime.wait_idle(), 15)
    first = str(provider.requests[0][0][-1].content)
    assert "billing/invoice.py lines" in first and "return sum(price * qty" in first
    assert "with_tax" not in first  # judged, and not shown: System 1 found it beside the point
    scouted = next(e for e in events if e["type"] == "scout")
    assert scouted["shown"][0]["path"] == "billing/invoice.py"


async def test_the_classic_loop_explores_by_itself(make_runtime, tmp_path):
    repo(tmp_path)
    runtime, provider, s1, _ = make_runtime(rule, lambda m, c: say("Fixed."), threshold=2.0)
    runtime.say(TASK)
    await asyncio.wait_for(runtime.wait_idle(), 15)
    assert "System 1 read the code" not in str(provider.requests[0][0])
    assert not any(kind == "noul" for kind, _ in s1.asked)


async def test_a_headless_run_searches_the_project_not_its_stdin(tmp_path):
    """Run with stdin on a pipe, as harness or CI runs are: the search must still read the project's files."""
    import os

    from callosum.scout import scout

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

    import callosum.scout as scout_module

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
