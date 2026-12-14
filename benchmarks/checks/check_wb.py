"""Workbook edit check by row label and column header: `set` cells hold their new values, `add` rows exist, Summary
cells named in `summary` are unchanged or moved by exactly their delta (or a formula), and nothing else changed.
  check_wb.py <original repo> '<spec json>'"""

import json
import subprocess
import sys

import openpyxl

F = "finance/Budget_FY2026.xlsx"
spec = json.loads(sys.argv[2])


def table(ws):
    rows = list(ws.iter_rows(values_only=True))
    h = next(i for i, r in enumerate(rows) if r[0] in ("Line item", "Department"))
    head = [str(c) for c in rows[h]]
    return head, {r[0]: dict(zip(head, r, strict=False)) for r in rows[h + 1 :] if r[0] is not None}, rows[:h]


old, new = openpyxl.load_workbook(sys.argv[1] + "/" + F), openpyxl.load_workbook(F)
assert old.sheetnames == new.sheetnames, new.sheetnames
sets = {(s, r, c): v for s, r, c, v in spec.get("set", [])}
adds = {(s, row["Line item"]): row for s, row in spec.get("add", [])}
for name in old.sheetnames:
    head, before, top = table(old[name])
    nhead, after, ntop = table(new[name])
    assert head == nhead and top == ntop, (name, nhead)
    extra = set(after) - set(before)
    assert extra == {r for s, r in adds if s == name}, (name, extra)
    gone = {r for s, r in spec.get("remove", []) if s == name}
    for label, row in before.items():
        if label in gone:
            assert label not in after, (name, "still there", label)
            continue
        assert label in after, (name, "lost", label)
        for col, v in row.items():
            got = after[label][col]
            if (name, label, col) in sets:
                assert got == sets[(name, label, col)], (name, label, col, got)
            elif name == "Summary" and col in spec.get("summary", {}).get(label, {}):
                ok = got in (v, v + spec["summary"][label][col]) or (isinstance(got, str) and got.startswith("="))
                assert ok, (name, label, col, v, got)
            else:
                assert got == v, (name, label, col, v, got)
    for (s, label), want in adds.items():
        if s == name:
            for col, v in want.items():
                assert after[label][col] in (v if isinstance(v, list) else [v]), (name, label, col, after[label][col])
sys.exit(subprocess.call([sys.executable, sys.argv[0].replace("check_wb", "same_except"), sys.argv[1], F]))
