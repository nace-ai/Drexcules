"""A workbook change must be conditional, atomic and confined to one ordinary cell."""

import os
import zipfile
from pathlib import Path

import openpyxl
import pytest
from openpyxl.styles import Font

from drexcules.tools import CODE_SPECS, SPECS
from test_changes import execute


def book(root: Path) -> Path:
    path = root / "rates.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "West"
    ws.append(["Item", "Count", "Total"])
    ws.append(["Cocoa & milk", 300, "=B2*2"])
    ws.append(["Soda", 20, 300])
    ws["B2"].font = Font(bold=True)
    ws["B2"].number_format = "#,##0"
    wb.create_sheet("East").append(["Cocoa & milk", 300])
    wb.save(path)
    wb.close()
    with zipfile.ZipFile(path, "a") as z:
        z.writestr("customXml/record.bin", b"keep me")
    path.chmod(0o640)
    return path


def unpack(path):
    with zipfile.ZipFile(path) as z:
        return {name: z.read(name) for name in z.namelist()}


def test_only_document_edits_pay_for_the_extended_schema():
    def args(tools):
        return next(s.parameters["properties"] for s in tools if s.name == "edit")

    assert {"tab", "cell", "row_label", "column_label"} <= args(SPECS).keys()
    assert not {"tab", "cell", "row_label", "column_label"} & args(CODE_SPECS).keys()


async def test_patch_one_numeric_cell_preserving_everything_else(tmp_path):
    path = book(tmp_path)
    before = unpack(path)
    job, r = await execute(
        tmp_path,
        "edit",
        path=path.name,
        tab="West",
        cell="b2",
        row_label="Cocoa & milk",
        old_text="300",
        new_text="375",
    )
    assert r.status == "ok" and "West!B2" in r.content
    assert "300" in job.change.preview and "375" in job.change.preview
    assert job.change.verified and "West!B2" in job.change.verified
    assert os.stat(path).st_mode & 0o777 == 0o640
    before["xl/worksheets/sheet1.xml"] = before["xl/worksheets/sheet1.xml"].replace(b"<v>300</v>", b"<v>375</v>", 1)
    assert before == unpack(path)
    wb = openpyxl.load_workbook(path)
    assert wb["West"]["B2"].font.bold and wb["West"]["B2"].value == 375
    assert wb["West"]["C2"].value == "=B2*2"
    assert wb["West"]["C3"].value == wb["East"]["B1"].value == 300
    wb.close()


async def test_match_a_unique_value_on_the_named_tab_and_escape_new_text(tmp_path):
    path = book(tmp_path)
    _, r = await execute(
        tmp_path, "edit", path=path.name, tab="West", old_text="Cocoa & milk", new_text="咖啡 & tea < small"
    )
    assert r.status == "ok" and "West!A2" in r.content
    wb = openpyxl.load_workbook(path)
    assert wb["West"]["A2"].value == "咖啡 & tea < small"
    assert wb["East"]["A1"].value == "Cocoa & milk"
    wb.close()


@pytest.mark.parametrize(
    "replace",
    [
        {"cell": "C2", "old_text": "=B2*2"},  # formula
        {"old_text": "300"},  # ambiguous
        {"cell": "B3", "old_text": "300"},  # stale
        {"cell": "A2", "old_text": "Cocoa & milk", "new_text": "=HYPERLINK()"},
        {"cell": "B2", "new_text": "99999999999999999999999999999"},
        {"cell": "B2", "new_text": "not a number"},
        {"cell": "B2", "replace_all": True},
        {"cell": "B2", "tab": "Unknown"},
        {"cell": "B2:C2"},
        {"cell": "B0"},
        {"cell": "B2", "tab": ""},
        {"cell": 3},
    ],
)
async def test_refuse_to_guess_or_overwrite_formulas(tmp_path, replace):
    path = book(tmp_path)
    before = path.read_bytes()
    job, r = await execute(
        tmp_path, "edit", **({"path": path.name, "tab": "West", "old_text": "300", "new_text": "275"} | replace)
    )
    assert r.status == "error" and not job.changed
    assert path.read_bytes() == before


async def test_invalid_book_and_non_xlsx_files_are_left_alone(tmp_path):
    for name in ["ledger.xlsx", "ledger.xlsm", "code.py"]:
        path = tmp_path / name
        path.write_bytes(b"amount = 120")
        _, r = await execute(tmp_path, "edit", path=name, tab="West", cell="B2", old_text="120", new_text="180")
        assert r.status == "error"
        assert path.read_bytes() == b"amount = 120"


@pytest.mark.parametrize("later_save", [False, True])
async def test_system_one_can_report_the_verified_cell_after_one_generation(make_runtime, tmp_path, later_save):
    import asyncio

    from test_loop import call

    path = book(tmp_path)

    def choose(name, state):
        if name == "move":
            if later_save and "West!B2 changed" in state:
                wb = openpyxl.load_workbook(path)
                wb["West"]["B2"] = 911
                wb.save(path)
                wb.close()
            return {"done" if "West!B2 changed" in state else "edit": 1}
        return {"receipt": 1, "yes": 0}

    def script(messages, choice):
        return call(
            "edit", path=path.name, tab="West", cell="B2", row_label="Cocoa & milk", old_text="300", new_text="375"
        )

    rt, provider, _, events = make_runtime(choose, script)
    rt.say("In the rates.xlsx workbook, set the West cocoa count to 375.")
    await asyncio.wait_for(rt.wait_idle(), 10)
    assert len(provider.requests) == 1 and rt.wrote and not rt.check.unchecked
    receipt = next(e["text"] for e in events if e.get("receipt"))
    if later_save:
        assert "375" not in receipt and "Verified" not in receipt
    else:
        assert "West!B2" in receipt and "375" in receipt
    assert not any(e.get("type") == "tool_start" and e.get("name") == "bash" for e in events)


async def test_concurrent_workbook_save_between_validation_and_commit_is_preserved(tmp_path, monkeypatch):
    from drexcules.workspace import cells

    path = book(tmp_path)
    with zipfile.ZipFile(path, "a") as z:
        z.comment = b"pending"
    info = path.stat()
    original = path.read_bytes()
    prepare = cells._prepare

    def simultaneous(*args):
        result = prepare(*args)
        # Another process changes the ZIP comment after the edited copy has been validated.
        with zipfile.ZipFile(path, "a") as z:
            z.comment = b"updated"
        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
        return result

    monkeypatch.setattr(cells, "_prepare", simultaneous)
    job, result = await execute(
        tmp_path,
        "edit",
        path=path.name,
        tab="West",
        cell="B2",
        row_label="Cocoa & milk",
        old_text="300",
        new_text="375",
    )
    assert job.change is None and result.status == "error"
    assert "changed during" in result.content
    assert path.read_bytes() == original.removesuffix(b"pending") + b"updated"


async def test_verified_cell_does_not_clear_an_outstanding_code_check(tmp_path, make_runtime):
    path = book(tmp_path)
    rt, _, _, _ = make_runtime(lambda *_: {}, lambda *_: None)
    cell, _ = await execute(
        tmp_path,
        "edit",
        path=path.name,
        tab="West",
        cell="B2",
        row_label="Cocoa & milk",
        old_text="300",
        new_text="375",
    )
    code, _ = await execute(tmp_path, "write", path="main.py", content="n=375")
    rt.batch = [code, cell]
    rt.check.note_unchecked()
    assert rt.check.unchecked
    rt.batch = [cell]
    rt.check.note_unchecked()
    assert rt.check.unchecked


async def test_old_value_in_two_rows_requires_independent_labels_even_with_an_address(tmp_path):
    path = book(tmp_path)
    before = path.read_bytes()
    base = dict(path=path.name, tab="West", old_text="300", new_text="400")
    for selector in (
        {"cell": "C3"},
        {"row_label": "Cocoa & milk", "cell": "C3"},
        {"row_label": "Soda", "column_label": "Count"},
    ):
        job, r = await execute(tmp_path, "edit", **base, **selector)
        assert r.status == "error" and not job.changed and path.read_bytes() == before
    job, r = await execute(tmp_path, "edit", **base, row_label="Cocoa & milk", column_label="Count")
    assert r.status == "ok" and "West!B2" in job.change.verified
    wb = openpyxl.load_workbook(path)
    assert wb["West"]["B2"].value == 400 and wb["West"]["C3"].value == 300
    wb.close()


async def test_match_by_labels_in_a_sheet_with_a_caption_and_two_identical_old_values(tmp_path):
    path = tmp_path / "book.xlsx"
    wb = openpyxl.Workbook()
    sheet = wb.active
    sheet.append(["Quarterly prices"])
    sheet.append([])
    sheet.append(["Item", "First", "Second"])
    sheet.append(["Coffee", 42, 42])
    sheet.append(["Tea", 42, 42])
    wb.save(path)
    wb.close()
    args = dict(path=path.name, tab="Sheet", row_label="Tea", old_text="42", new_text="50")
    _, r = await execute(tmp_path, "edit", **args)
    assert r.status == "error"
    job, r = await execute(tmp_path, "edit", **args, column_label="Second")
    assert r.status == "ok" and "Sheet!C5" in job.change.verified
    wb = openpyxl.load_workbook(path)
    assert list(wb.active.values)[-2:] == [("Coffee", 42, 42), ("Tea", 42, 50)]
    wb.close()
