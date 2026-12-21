"""Change one existing literal in an XLSX file without resaving the workbook.

Only replace the bytes inside the chosen XML text node. Re-serializing an
entire office file can discard formatting, extensions and cached results.
"""

from __future__ import annotations

import asyncio
import copy
import io
import os
import re
import stat
import zipfile
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.parsers import expat
from xml.sax.saxutils import escape

from drexcules.changes import Change, Conflict, Fingerprint, commit, fingerprint
from drexcules.secret_files import secret

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
CELL = re.compile(r"([A-Z]{1,3})([1-9][0-9]{0,6})")
NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]{1,3})?")
MAX_BYTES = 8 << 20


def _xml(raw: bytes) -> ET.Element:
    if len(raw) > MAX_BYTES or b"\0" in raw or b"<!DOCTYPE" in raw:
        raise Conflict("Unsupported or oversized workbook XML.")
    return ET.fromstring(raw.decode("utf-8"))


def _sheet(book: zipfile.ZipFile, tab: str) -> str:
    root = _xml(book.read("xl/workbook.xml"))
    matches = [s for s in root.iter(NS + "sheet") if s.get("name") == tab]
    if len(matches) != 1:
        raise Conflict("Use the exact name of one existing worksheet in tab.")
    rid = matches[0].attrib[f"{{{REL}}}id"]
    rels = _xml(book.read("xl/_rels/workbook.xml.rels"))
    (link,) = [s for s in rels if s.get("Id") == rid and s.get("Type") == f"{REL}/worksheet"]
    target = link.attrib["Target"]
    part = target[1:] if target.startswith("/") else "xl/" + target
    if link.get("TargetMode", "Internal") != "Internal" or not re.fullmatch(r"xl/worksheets/[\w.-]+\.xml", part):
        raise Conflict("Unsupported worksheet link.")
    return part


def _literal(cell: ET.Element) -> ET.Element | None:
    """Formula caches, shared/rich strings and empty or compound cells are not plain literals."""
    if len(cell) != 1:
        return None
    kind = cell.get("t", "n")
    if kind == "n" and cell[0].tag == NS + "v":
        return cell[0]
    if kind == "inlineStr" and cell[0].tag == NS + "is" and len(cell[0]) == 1 and cell[0][0].tag == NS + "t":
        return cell[0][0]
    return None


def _match(sheet: ET.Element, address: str, old: str, row_label: str, column_label: str) -> tuple[str, ET.Element]:
    """A table preview can omit title and spacer rows. Never trust inferred coordinates to break a tie."""
    if sheet.find(NS + "sheetProtection") is not None:
        raise Conflict("This worksheet is protected.")
    rows: set[int] = set()
    headers: dict[str, int] = {}
    places = []
    for cell in sheet.iter(NS + "c"):
        at = cell.get("r", "")
        position = CELL.fullmatch(at)
        value = _literal(cell)
        if value is None or not value.text or len(value) or not position:
            continue
        col, row = position[1], int(position[2])
        if value.text == row_label:
            rows.add(row)
        if value.text == column_label:
            headers[col] = min(headers.get(col, row), row)
        numeric = value.tag == NS + "v" and NUMBER.fullmatch(old) and NUMBER.fullmatch(value.text)
        if old == value.text or (numeric and Decimal(old) == Decimal(value.text)):
            places.append((at, value, col, row))
    matches = [
        (at, value)
        for at, value, col, row in places
        if (not row_label or row in rows) and (not column_label or headers.get(col, row) < row)
    ]
    if not matches:
        raise Conflict(
            "No matching plain number or inline text with those labels. Check the exact row, column, tab and old_text. "
            "Formula and shared-string cells need a workbook-aware script."
        )
    if len(matches) != 1:
        raise Conflict("That value occurs more than once. Supply the exact row_label and column_label from the table.")
    if address and address != matches[0][0]:
        raise Conflict("The supplied address disagrees with the matching cell. Check the labels and old_text.")
    return matches[0]


def _replace(raw: bytes, sheet: ET.Element, value: ET.Element, new: str) -> bytes:
    if value.tag == NS + "v":
        if (
            not NUMBER.fullmatch(new)
            or len(Decimal(new).as_tuple().digits) > 15
            or not -307 <= Decimal(new).adjusted() <= 307
        ):
            raise Conflict("Supply a plain, finite number with at most 15 significant digits.")
    elif new.startswith("=") or new.strip() != new or re.search(r"_x[0-9a-fA-F]{4}_", new):
        raise Conflict("Use plain text without formula syntax, Excel escapes or edge whitespace.")

    # Locate the chosen element by preorder index. XML attribute order, entity
    # escaping and namespace prefixes can all vary across producers.
    remaining = next(i for i, node in enumerate(sheet.iter()) if node is value)
    parser = expat.ParserCreate()
    start = end = -1

    def opened(_tag, _attributes):
        nonlocal remaining, start
        if remaining == 0:
            start = raw.index(b">", parser.CurrentByteIndex) + 1
        remaining -= 1

    def closed(_tag):
        nonlocal end
        if start >= 0 and end < 0:
            end = parser.CurrentByteIndex

    parser.StartElementHandler = opened
    parser.EndElementHandler = closed
    parser.Parse(raw, True)
    if not 0 <= start < end or b"<" in raw[start:end]:
        raise Conflict("The cell does not contain one plain value.")
    patched = raw[:start] + escape(new).encode() + raw[end:]
    value.text = new
    if ET.tostring(_xml(patched)) != ET.tostring(sheet):
        raise Conflict("Cell verification failed. No workbook changes were saved.")
    return patched


def _prepare(
    target: Path, tab: str, cell: str, old: str, new: str, row: str, column: str
) -> tuple[os.stat_result, Fingerprint, bytes, str]:
    info = target.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES or not os.access(target, os.W_OK):
        raise Conflict("Use a writable local workbook up to 8 MiB.")
    result = io.BytesIO()
    try:
        original = target.read_bytes()
        expected = fingerprint(original)
        with zipfile.ZipFile(io.BytesIO(original)) as book:
            parts = book.infolist()
            if (
                len(parts) > 1024
                or len(set(book.namelist())) != len(parts)
                or sum(p.file_size for p in parts) > 4 * MAX_BYTES
                or any(
                    p.flag_bits & 1
                    or p.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                    or p.filename.lower().startswith("_xmlsignatures/")
                    or p.filename.lower().endswith("vbaproject.bin")
                    for p in parts
                )
            ):
                raise Conflict("Unsupported, signed or oversized workbook.")
            part = _sheet(book, tab)
            raw = book.read(part)
            sheet = _xml(raw)
            at, value = _match(sheet, cell, old, row, column)
            if value.text == new:
                return info, expected, b"", at
            updated = _replace(raw, sheet, value, new)
            with zipfile.ZipFile(result, "w") as out:
                out.comment = book.comment
                for item in parts:
                    out.writestr(copy.copy(item), updated if item.filename == part else book.read(item))
        with zipfile.ZipFile(result) as check:
            if check.read(part) != updated:
                raise Conflict("Unable to verify the updated worksheet.")
        return info, expected, result.getvalue(), at
    except Conflict:
        raise
    except (
        ValueError,
        KeyError,
        RuntimeError,
        zipfile.BadZipFile,
        ET.ParseError,
        expat.ExpatError,
        RecursionError,
    ) as e:
        raise Conflict("Could not validate this workbook. No changes made.") from e


async def edit(root: Path, path: Path, target: Path, args: dict) -> tuple[str, Change | None, Fingerprint | None]:
    tab, cell, old, new, row, column = (
        args.get(k, "") for k in ("tab", "cell", "old_text", "new_text", "row_label", "column_label")
    )
    if (
        path.suffix.lower() != ".xlsx"
        or target.suffix.lower() != ".xlsx"
        or not target.is_relative_to(root)
        or secret(str(path))
        or secret(str(target))
        or args.get("replace_all")
        or not all(isinstance(v, str) for v in (tab, cell, old, new, row, column))
        or not tab
        or not old
        or not new
        or (cell and not CELL.fullmatch(cell.upper()))
        or max(len(old), len(new)) > 4096
    ):
        raise Conflict("To edit one .xlsx cell, give its tab, exact old_text and new_text, and optional A1 cell.")
    # No writes on the worker thread. A stop during validation leaves the file alone.
    info, expected, data, at = await asyncio.to_thread(_prepare, target, tab, cell.upper(), old, new, row, column)
    label = f"{tab}!{at}"
    if not data:
        return f"unchanged {path} ({label} already identical)", None, None
    commit(target, info, data, expected=expected)
    relative = target.relative_to(root).as_posix()
    report = (
        f"{label} changed from {old[:100]!r} to {new[:100]!r}. Other cells preserved. Formulas were not recalculated."
    )
    preview = f"@@ {label} @@\n-{old[:240]!r}\n+{new[:240]!r}"
    return f"Verified {report}", Change(relative, False, preview=preview, verified=report), fingerprint(data)
