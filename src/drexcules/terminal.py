"""Line-oriented views for interactive terminals and pipelines. JSON events are handled separately."""

from __future__ import annotations

import re
import sys

from drexcules.verification import outcome

DIM, BOLD, CYAN, MAGENTA, GREEN, RED, YELLOW = (2, 1, 36, 35, 32, 31, 33)
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
GENERATING = {
    "edit": "Write the change",
    "run": "Write a command",
    "answer": "Compose an answer",
    "speak": "Report progress",
    "ask": "Ask for clarification",
    "done": "Summarize the result",
    "last": "Check for unfinished work",
}


def plain(text: str) -> str:
    """Never let a file, a tool or the generator send control sequences to the terminal."""
    return CONTROL.sub("", text.replace("\r\n", "\n"))


def price_label(total: float, incomplete: int) -> str:
    """Never let a missing price or discarded stream read as a fully priced run."""
    if not total:
        return "cost unavailable" if incomplete else ""
    # Small decision batches can cost less than the display precision.
    amount = "<$0.0001" if total < 0.0001 else f"~${total:.4f}"
    return amount + (" (partial)" if incomplete else "")


def count(number: int, unit: str) -> str:
    return f"{number:,} {unit}{'' if number == 1 else 's'}"


def change_size(change: dict) -> str:
    if change.get("added") is None or change.get("removed") is None:
        return "Created" if change.get("created") else "Updated"
    return f"+{change['added']} −{change['removed']}"


def tool_detail(event: dict, *, check: bool = False) -> str:
    if change := event.get("change"):
        return change_size(change)
    text = event.get("content", "")
    if check or not event["ok"]:
        _, tail = outcome(text)
        if not event["ok"]:
            problem = next((s for s in reversed(text.splitlines()) if re.search(r"\w+(?:Error|Exception): ", s)), "")
            if problem:
                tail = problem.strip()
        return plain(tail[:160])
    return ""


class AnswerOnly:
    """Keep stdout composable. Progress and intermediate drafts do not become the final answer."""

    def __init__(self):
        self.answer = ""

    def __call__(self, event: dict) -> None:
        kind = event["type"]
        if kind in ("error", "s1_error", "limit") or (kind == "agent" and event.get("kind") == "error"):
            print(plain(event["text"]), file=sys.stderr, flush=True)
        elif kind == "agent" and not event.get("status") and event["kind"] != "speak":
            self.answer = plain(event["text"]).strip()
        elif kind == "finished":
            if self.answer:
                print(self.answer, flush=True)
            self.answer = ""


class Printer:
    """Show who acted, what changed and how the check went. Full decisions are opt-in."""

    def __init__(self, color: bool, *, verbose: bool = False) -> None:
        self.color, self.verbose = color, verbose
        self.jobs: dict[str, tuple[int, str]] = {}
        self.demo = False

    def c(self, code: int, text: str) -> str:
        clean = plain(text)
        return f"\033[{code}m{clean}\033[0m" if self.color else clean

    def line(self, who: str, text: str) -> str:
        color = {"S1": CYAN, "S2": MAGENTA}.get(who, DIM)
        return self.c(color, f"  {who:<4}") + plain(text)

    def __call__(self, e: dict) -> None:
        t, out = e["type"], ""
        if t == "demo":
            self.demo = True
            out = self.c(BOLD, e["text"])
        elif t == "user":
            out = self.c(BOLD, f"\nYou   {e['text']}\n")
        elif t == "decision" and (self.verbose or e["fallback"] or e["action"] == "hold"):
            probs = "  ".join(f"{k} {v:.2f}" for k, v in sorted(e["probabilities"].items(), key=lambda kv: -kv[1]) if v)
            tag = "fallback" if e["fallback"] else probs or "rule"
            out = self.line("S1", f"{e['name']} → {e['action']}  {tag}  {e['latency_ms']:.0f}ms")
        elif t in ("look", "scout", "doc_scout"):
            paths = []
            for item in e["shown"]:
                place = (
                    f" p{item['page']}"
                    if item.get("page")
                    else (f":{item['start']}-{item['end']}" if item.get("start") else "")
                )
                paths.append(item["path"] + place)
            if paths or e.get("error"):
                out = self.line("S1", "Open  " + (", ".join(paths) or e["error"]))
            elif self.verbose:
                out = self.line("S1", f"Inspect  {e.get('what') or 'project'}")
        elif t == "git":
            out = self.line("S1", f"Git {e['scope']}  ·  {count(len(e['paths']), 'path')} shown")
        elif t == "forget":
            out = self.line("S1", f"Condense context  ·  {e['chars']:,} characters set aside")
        elif t in ("index_start", "index_done"):
            out = self.line("S1", f"Index  {e.get('folder') or e.get('killed') or e.get('line')}")
        elif t == "indexing" and (e.get("error") or (self.verbose and e.get("finished"))):
            out = self.line("S1", "Index  " + (e.get("error") or f"{e.get('total')} files"))
        elif t == "search":
            found = count(len(e.get("shown", [])), "result")
            how = "Keyword search" if e.get("tier") == "keywords" else "Tree search"
            out = self.line("S1", f"{how}  ·  {e.get('error') or found}  ·  {e.get('seconds', 0):.1f}s")
        elif t == "s2_start":
            out = self.line("S2", GENERATING.get(e["kind"], e["kind"]))
        elif t == "s2_done" and e["calls"] and e["text"].strip():
            out = self.line("S2", e["text"].strip()[:300])
        elif t == "tool_start":
            name = e["name"]
            action = e.get("owner") or ("command" if name == "bash" else name)
            self.jobs[e["id"]] = e["number"], action
            if self.verbose or name != "look":
                who = "S1" if e.get("own") or name == "look" else ""
                text = " ".join(e["summary"].split())[:160]
                tag = f"#{e['number']} " if self.verbose else ""
                out = self.line(who, f"{tag}{action.capitalize()}  {text}")
        elif t == "tool_done":
            number, action = self.jobs.pop(e["id"], (0, ""))
            if self.verbose or action != "look" or not e["ok"]:
                mark = {"done": "✓" if e["ok"] else "✗", "killed": "■ stopped", "refused": "⊘ held"}[e["status"]]
                detail = tool_detail(e, check=action == "check")
                tag = f"#{number} " if self.verbose else ""
                out = self.c(GREEN if e["ok"] else RED, f"      {tag}{mark} {detail}".rstrip())
                if self.verbose:
                    out += self.c(DIM, f"  {e['elapsed']:.1f}s")
                if change := e.get("change"):
                    edits = [s for s in change.get("preview", "").splitlines() if s.startswith(("-", "+"))]
                    for line in edits[:6]:
                        out += self.c(GREEN if line[0] == "+" else RED, f"\n        {line[:150]}")
                    if len(edits) > 6:
                        out += self.c(DIM, "\n        …")
        elif t == "tool_detached":
            out = self.c(YELLOW, f"      ↷ #{e['number']} is running in the background")
        elif t == "agent":
            who = "S1" if e.get("status") or e.get("receipt") else "S2"
            out = "\n" + self.line(who, e["text"].strip())
        elif t == "s2_cancelled":
            out = self.c(YELLOW, "  S2  Cancelled")
        elif t in {"error", "s1_error", "limit"}:
            out = self.c(RED, e["text"])
        elif t == "finished":
            r = e.get("this_request", e)
            total = r.get("s1_cost_usd", 0) + r.get("s2_cost_usd", 0)
            end = "Stopped" if e["stopped"] else "Finished"
            requests = r.get("s1_requests", r["s1_asks"])
            stats = f"S1 {count(requests, 'decision request')}  ·  S2 {count(r['s2_calls'], 'generation')}"
            label = price_label(total, r.get("cost_incomplete", 0))
            price = "" if self.demo or not label else f"  ·  {label}"
            out = self.c(DIM, f"\n{end} in {e['elapsed']:.1f}s  ·  {stats}{price}")
        if out:
            print(out, flush=True)
