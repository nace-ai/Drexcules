"""Text and tables out of documents: PDFs (OCR for a scanned page with `drexcules[ocr]`), Word documents, workbooks,
CSV/TSV and Parquet files.

A document comes out as pages of text (a PDF's pages, a workbook's tabs, a Word document in parts of about 3,000
characters) and, for data, tables: each a DuckDB view over a file under the folder (the CSV or Parquet file itself,
or a CSV staged from a workbook tab). Each library is imported on use, so Drexcules runs without the extra.

Adapted from Nace's nace-harness (`intern/extensions/workspace/documents.py`, Apache-2.0): the page lines of words
and OCR boxes (`lines`, `_tilt`), the OCR cache, a sheet's header row, the table profile.
"""

from __future__ import annotations

import csv
import hashlib
import itertools
import json
import re
import statistics
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from drexcules.workspace import cache

#: Binary office files grep cannot read: what makes a folder worth an index.
DOCUMENTS = frozenset({".pdf", ".docx", ".xlsx", ".xlsm", ".xls", ".parquet"})
WORKBOOKS = frozenset({".xlsx", ".xlsm", ".xls"})
TABLE_FILES = frozenset({".csv", ".tsv", ".parquet"})
#: What the index holds: documents, and plain-text tables for their columns and the `sql` tool.
INDEXED = DOCUMENTS | TABLE_FILES
LIBRARIES = {"duckdb": "duckdb", "pymupdf": "pymupdf", "openpyxl": "openpyxl", "docx": "python-docx"}
INSTALL = (
    "The user can add document support from the Drexcules checkout with uv tool install --force '.[workspace]' "
    "(use '.[workspace,ocr]' for scanned pages)."
)

OCR_MIN_CHARS = 20
OCR_MAX_SIDE = 4096
OCR_MISSING = "OCR unavailable"
OCR_MODELS = {
    "Det.model_path": "PP-OCRv6_det_small.onnx",
    "Rec.model_path": "PP-OCRv6_rec_small.onnx",
    "Cls.model_path": "ch_ppocr_mobile_v2.0_cls_mobile.onnx",
}
OCR_DPI = 200
PART_CHARS = 3000  # a Word document's "page": a part of about this many characters, cut at a heading when it can be
HEAD_ROWS = 20
PROFILE_COLUMNS = 64
PROFILE_VALUES = 12
HEADER_ROWS = 5
HEADER_SHARE = 2 / 3
_UNSAFE = re.compile(r"\W+")

Box = tuple[float, float, float, float, str]


@dataclass
class Table:
    name: str  # the view's name in the `sql` tool
    source: str  # the file under the folder, `#tab` for a workbook's
    sheet: int = 0  # one-based tab number for staged workbooks
    rows: int = 0
    columns: list[str] = field(default_factory=list)
    profile: str = ""

    def card(self) -> str:
        cols = ", ".join(self.columns[:16]) + (f", +{len(self.columns) - 16} more" if len(self.columns) > 16 else "")
        return f"table {self.name} ({self.source}): {self.rows} rows; columns {cols}"

    def to_json(self) -> dict:
        return asdict(self)


@dataclass
class Doc:
    pages: list[str]
    titles: list[str]  # each page's title: its section, or "page n", "tab X"
    tables: list[Table] = field(default_factory=list)
    note: str = ""


def missing() -> list[str]:
    """The packages documents need that are not installed."""
    import importlib.util

    return [pkg for mod, pkg in LIBRARIES.items() if importlib.util.find_spec(mod) is None]


def ocr_available() -> bool:
    import importlib.util

    return all(importlib.util.find_spec(m) is not None for m in ("cv2", "rapidocr", "onnxruntime"))


def retry_ocr(note: str) -> bool:
    """Try again after installing the OCR extra, including indexes from earlier releases."""
    return (
        isinstance(note, str)
        and (OCR_MISSING in note or any(f"install {old}[ocr]" in note for old in ("drexcules", "drexon", "callosum")))
        and ocr_available()
    )


def extract(path: Path, root: Path, home: Path) -> Doc:
    """The pages and tables of the file at `path` under `root`; `home` keeps staged tables and OCR."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _pdf(path, home)
    if suffix == ".docx":
        return _docx(path)
    if suffix in WORKBOOKS:
        return _workbook(path, root, home)
    if suffix in TABLE_FILES:
        return table_file(path, root)
    raise ValueError(f"not a document: {path.name}")


# ------------------------------------------------------------------ PDF
def _pdf(path: Path, home: Path) -> Doc:
    import pymupdf

    pages: list[str] = []
    scanned = recognized = 0
    ocr = PageOcr(path, home)
    with pymupdf.open(path) as doc:
        for page in doc:
            words = page.get_text("words")
            text = lines([(float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4])) for w in words])
            # A short title or an empty separator is not a scan. Keep any existing
            # text layer if optional OCR is missing or fails to recognize a page.
            if len(text.strip()) < OCR_MIN_CHARS and any(
                kind not in ("fill-text", "stroke-text", "ignore-text") for kind, _ in page.get_bboxlog()
            ):
                scanned += 1
                if found := ocr(page):
                    text, recognized = found, recognized + 1
            pages.append(text)
        toc = [(int(level), str(title).strip(), int(page)) for level, title, page in doc.get_toc() if page >= 1]
    titles = [f"page {n}" for n in range(1, len(pages) + 1)]
    for _, title, first in sorted(toc, key=lambda t: (t[2], t[0])):  # the innermost section that starts on or before
        for n in range(first, len(pages) + 1):
            titles[n - 1] = f"page {n}: {title}"
    note = f"{len(pages)} pages"
    if recognized:
        note += f", {recognized} OCR'd"
    if missed := scanned - recognized:
        note += f", {missed} possible scans without OCR text"
        if ocr.problem:
            note += f" ({ocr.problem})"
    return Doc(pages, titles, note=note)


class PageOcr:
    """OCR of a PDF's pages as text lines, each page's boxes kept in `<home>/ocr/` by the file's content, so no
    page is OCR'd twice (a rebuild, a copy, a later `read`). None when a page needs it and the OCR extra is missing."""

    def __init__(self, path: Path, home: Path) -> None:
        self.path, self.home = path, home
        self._folder: Path | None = None
        self._engine: Any = None
        self.problem = ""

    @property
    def folder(self) -> Path:
        if self._folder is None:
            with self.path.open("rb") as source:
                digest = hashlib.file_digest(source, "sha256").hexdigest()
            self._folder = self.home / "ocr" / f"{digest}-ppocr6-{OCR_DPI}"
        return self._folder

    def __call__(self, page: Any) -> str | None:
        relative = self.folder.relative_to(self.home) / f"{page.number + 1}.json"
        kept = cache.file(self.home, relative)
        try:
            boxes = [tuple(b) for b in json.loads(kept.read_text(encoding="utf-8"))]
            if not all(
                len(b) == 5 and isinstance(b[4], str) and all(isinstance(n, (int, float)) for n in b[:4]) for b in boxes
            ):
                raise ValueError("Incomplete OCR page")
        except (FileNotFoundError, ValueError, TypeError):
            if not ocr_available():
                self.problem = f"{OCR_MISSING}. Add '.[workspace,ocr]' from the Drexcules checkout."
                return None
            try:
                boxes = self._recognize(page)
            except Exception as exc:
                # An optional native engine may be installed but unusable. A
                # failure on one page must not discard the rest of the PDF.
                self.problem = f"OCR failed with {type(exc).__name__}"
                return None
            cache.publish(self.home, relative, json.dumps(boxes))
        # The recognizer is Chinese-English: a full stop in a figure comes back as the ideographic one.
        return lines(boxes).replace("。", ".")  # type: ignore[arg-type]

    def _recognize(self, page: Any) -> list[Box]:
        import numpy as np
        import pymupdf

        if self._engine is None:
            import cv2
            import rapidocr

            directory = Path(rapidocr.__file__).parent / "models"
            models = {key: str(directory / file) for key, file in OCR_MODELS.items()}
            if not all(Path(model).is_file() for model in models.values()):
                raise FileNotFoundError("Reinstall the rapidocr wheel with bundled models.")
            cv2.setNumThreads(1)
            # Supply every path so the runtime cannot download missing weights.
            self._engine = rapidocr.RapidOCR(
                params={
                    **models,
                    "Global.log_level": "error",
                    "EngineConfig.onnxruntime.intra_op_num_threads": 2,
                    "EngineConfig.onnxruntime.inter_op_num_threads": 1,
                }
            )
        scale = min(OCR_DPI / 72, OCR_MAX_SIDE / max(page.rect.width, page.rect.height))
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale))
        image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.h, pix.w, pix.n)[:, :, :3]
        # Padded white to multiples of 32, so the detector's resize is the identity: OpenCV's resize segfaults on
        # some near-identity sizes.
        height, width = -(-pix.h // 32) * 32, -(-pix.w // 32) * 32
        padded = np.full((height, width, 3), 255, dtype=np.uint8)
        padded[: pix.h, : pix.w] = image if pix.n >= 3 else image[:, :, :1]
        found = self._engine(padded)
        boxes: list[Box] = []
        if found.boxes is None or found.txts is None:
            return boxes
        for box, text in zip(found.boxes, found.txts, strict=True):
            xs, ys = [float(p[0]) for p in box], [float(p[1]) for p in box]
            boxes.append((min(xs), min(ys), max(xs), max(ys), str(text)))
        return boxes


def lines(boxes: list[Box]) -> str:
    """Words (or OCR boxes) as the lines of the page: top to bottom, each left to right, a wide gap as two spaces,
    so a table's row is one line. Text set sideways is left in the order it came."""
    if not boxes:
        return ""
    long = [b for b in boxes if len(b[4]) >= 3]
    if long and sum(b[3] - b[1] > b[2] - b[0] for b in long) > len(long) / 2:
        return "\n".join(b[4] for b in boxes)
    height = statistics.median(b[3] - b[1] for b in boxes)
    if slope := _tilt(boxes, height):  # a scan set askew: rows read level
        boxes = [(b[0], b[1] - slope * (b[0] + b[2]) / 2, b[2], b[3] - slope * (b[0] + b[2]) / 2, b[4]) for b in boxes]
    rows: list[list[Box]] = []
    top = bottom = 0.0
    for box in sorted(boxes, key=lambda b: (b[1] + b[3]) / 2):
        middle = (box[1] + box[3]) / 2
        if rows and top <= middle <= bottom:
            rows[-1].append(box)
        else:
            rows.append([box])
            margin = (box[3] - box[1]) * 0.15
            top, bottom = box[1] + margin, box[3] - margin
    out = []
    for row in rows:
        row.sort(key=lambda b: b[0])
        text = row[0][4]
        for before, box in itertools.pairwise(row):
            text += ("  " if box[0] - before[2] > 0.6 * height else " ") + box[4]
        out.append(text)
    return "\n".join(out)


def _tilt(boxes: list[Box], height: float) -> float:
    """How far the page's lines fall per unit across, 0 when level: the slope that stacks the boxes' middles into the
    fewest bands, searched coarse then fine."""

    def sharpness(slope: float) -> float:
        bands: dict[int, float] = {}
        for b in boxes:
            band = int(((b[1] + b[3]) / 2 - slope * (b[0] + b[2]) / 2) // (height / 3))
            bands[band] = bands.get(band, 0.0) + b[2] - b[0]
        return sum(w * w for w in bands.values())

    coarse = max((s / 1000 for s in range(-40, 41, 4)), key=sharpness)
    best = max((coarse + s / 1000 for s in range(-3, 4)), key=sharpness)
    return best if sharpness(best) > 1.1 * sharpness(0.0) else 0.0


# ------------------------------------------------------------------ Word
def _docx(path: Path) -> Doc:
    import docx
    from docx.table import Table as DocxTable
    from docx.text.paragraph import Paragraph

    document = docx.Document(str(path))
    out: list[tuple[str, bool]] = []  # (line, is a heading)
    for child in document.element.body.iterchildren():
        if child.tag.endswith("}p"):
            paragraph = Paragraph(child, document)
            text = paragraph.text.strip()
            if not text:
                continue
            style = (paragraph.style.name if paragraph.style is not None else "") or ""
            heading = style == "Title" or style.startswith("Heading")
            if style == "Title":
                text = f"# {text}"
            elif style.startswith("Heading") and (level := style.removeprefix("Heading").strip()).isdigit():
                text = f"{'#' * min(int(level) + 1, 6)} {text}"
            out.append((text, heading))
        elif child.tag.endswith("}tbl"):
            for row in DocxTable(child, document).rows:
                out.append(("| " + " | ".join(" ".join(cell.text.split()) for cell in row.cells) + " |", False))
    pages: list[str] = []
    titles: list[str] = []
    current: list[str] = []
    heading_now = ""  # the heading the text is under
    for text, heading in out:
        size = sum(len(x) + 1 for x in current)
        if current and (size + len(text) > PART_CHARS or (heading and size > PART_CHARS // 2)):
            pages.append("\n".join(current))
            current = []
        if heading:
            heading_now = text.lstrip("# ")
        if not current:
            titles.append(heading_now)  # a part is titled by the heading it starts under
        current.append(text)
    if current:
        pages.append("\n".join(current))
    titles = [f"part {n}" + (f": {t}" if t else "") for n, t in enumerate(titles, 1)]
    return Doc(pages, titles, note=f"{len(pages)} parts of about {PART_CHARS:,} characters")


# ------------------------------------------------------------------ tables
def table_name(rel: str, sheet: str = "") -> str:
    """A DuckDB name from the path under the folder (and the tab), unique across it."""
    stem = rel.rsplit(".", 1)[0]
    name = _UNSAFE.sub("_", stem.replace("/", "__") + (f"__{sheet}" if sheet else "")).strip("_").lower()
    return name if name and not name[0].isdigit() else f"t_{name}"


def literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def connect(root: Path, paths: list[Path] | None = None) -> Any:
    """For user queries allow the enumerated data files only. Extraction runs trusted statements."""
    import duckdb

    con = duckdb.connect()
    con.execute("SET file_search_path = ?", [str(root)])
    if paths is not None:
        con.execute("SET allow_persistent_secrets = false")
        con.execute("SET autoinstall_known_extensions = false")
        con.execute("SET autoload_known_extensions = false")
        con.execute("SET allow_community_extensions = false")
        con.execute("SET allowed_paths = ?", [[str(p) for p in paths]])
        con.execute("SET enable_external_access = false")
        con.execute("SET lock_configuration = true")
    return con


def file_name(path: Path, root: Path) -> str:
    name = table_name(path.relative_to(root).as_posix())
    if any(path.with_suffix(s).exists() for s in TABLE_FILES - {path.suffix.lower()}):
        name = f"{name}_{path.suffix[1:].lower()}"  # a.csv beside a.parquet: each its own table
    return name


def view(con: Any, name: str, path: Path, *, sheet: bool = False) -> None:
    """Derive the entire statement here. An index supplies metadata only."""
    import duckdb

    if not re.fullmatch(r"\w+", name):
        raise ValueError("Invalid table name")
    file = literal(str(path))
    sql = f'CREATE OR REPLACE VIEW "{name}" AS SELECT * FROM '
    if sheet:
        con.execute(sql + f"""read_csv({file}, header=true, delim=',', quote='"', escape='"', strict_mode=false)""")
    elif path.suffix.lower() == ".parquet":
        con.execute(sql + f"read_parquet({file})")
    else:
        try:
            con.execute(sql + f"read_csv({file})")
            con.execute(f'DESCRIBE "{name}"')
        except duckdb.InvalidInputException:
            con.execute(sql + f"read_csv({file}, encoding='latin-1')")


def table_file(path: Path, root: Path) -> Doc:
    rel = path.relative_to(root).as_posix()
    name = file_name(path, root)
    con = connect(root, [path])
    view(con, name, path)
    table = profile(con, Table(name, rel))
    return Doc([render(con, table, path.name)], [f"table {name}"], [table], note=f"{table.rows} rows")


def _workbook(path: Path, root: Path, home: Path) -> Doc:
    rel = path.relative_to(root).as_posix()
    con = connect(root)
    pages, titles, tables = [], [], []
    for n, (title, rows) in enumerate(_tabs(path), 1):
        if not rows:
            pages.append(f"# tab {title}\n(empty tab)")
            titles.append(f"tab {title}")
            continue
        name = table_name(rel, title)
        staged = home / "tables" / f"{rel}.{n}.csv"
        caption = _stage(rows, home, staged)
        view(con, name, staged, sheet=True)
        table = profile(con, Table(name, f"{rel}#{title}", sheet=n))
        tables.append(table)
        pages.append(render(con, table, f"tab {title}" + (f": {caption}" if caption else "")))
        titles.append(f"tab {title}" + (f": {caption}" if caption else ""))
    return Doc(pages, titles, tables, note=f"{len(pages)} tabs")


def _tabs(path: Path) -> list[tuple[str, list[list[Any]]]]:
    if path.suffix.lower() == ".xls":
        import xlrd

        book = xlrd.open_workbook(str(path))
        return [
            (s.name, _trimmed([[v if v != "" else None for v in s.row_values(r)] for r in range(s.nrows)]))
            for s in book.sheets()
        ]
    import openpyxl

    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        return [(s.title, _trimmed([list(r) for r in s.iter_rows(values_only=True)])) for s in book.worksheets]
    finally:
        book.close()


def _trimmed(rows: list[list[Any]]) -> list[list[Any]]:
    """Without empty rows and the empty columns right of the data (a sheet formatted out to column XFD)."""
    rows = [r for r in rows if any(v is not None for v in r)]
    width = max((i + 1 for r in rows for i, v in enumerate(r) if v is not None), default=0)
    return [r[:width] for r in rows]


def _header_row(rows: list[list[Any]]) -> int:
    """The first of the top rows mostly filled with strings: office sheets often open with a title row."""
    width = max(len(r) for r in rows)
    for i, row in enumerate(rows[:HEADER_ROWS]):
        filled = [v for v in row if v is not None]
        if len(filled) >= HEADER_SHARE * width and sum(isinstance(v, str) for v in filled) >= HEADER_SHARE * len(
            filled
        ):
            return i
    return 0


def _stage(rows: list[list[Any]], home: Path, staged: Path) -> str:
    """A tab's rows as a CSV with its header first; returns the rows above the header as a caption."""
    at = _header_row(rows)
    caption = " ".join(str(v).strip() for r in rows[:at] for v in r if v is not None)[:200]
    header = [" ".join(str(v).split()) if v is not None else f"col{i}" for i, v in enumerate(rows[at], 1)]
    with cache.writer(home, staged.relative_to(home)) as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows[at + 1 :])
    return caption


def profile(con: Any, table: Table) -> Table:
    """The table's row count and a line per column: its type, and (up to PROFILE_COLUMNS columns) its range,
    distinct count and nulls, and the values of a column with at most PROFILE_VALUES of them."""
    name = table.name
    table.rows = int((con.execute(f'SELECT count(*) FROM "{name}"').fetchone() or (0,))[0])
    described = con.execute(f'DESCRIBE "{name}"').fetchall()
    table.columns = [str(row[0]) for row in described]
    if len(table.columns) > PROFILE_COLUMNS:
        table.profile = "\n".join(f"{c} ({k})" for c, k, *_ in described)
        return table
    out = []
    summary = con.execute(f'SUMMARIZE "{name}"').fetchall()
    few = [str(r[0]) for r in summary if r[4] is not None and int(r[4]) <= PROFILE_VALUES]
    values: dict[str, list[str]] = {}
    if few:
        quoted = ['"' + c.replace('"', '""') + '"' for c in few]
        lists = ", ".join(f"list(DISTINCT {q} ORDER BY {q}) FILTER (WHERE {q} IS NOT NULL)" for q in quoted)
        got = con.execute(f'SELECT {lists} FROM "{name}"').fetchone() or ()
        values = {c: [str(v)[:40] for v in g] for c, g in zip(few, got, strict=False) if g and len(g) <= PROFILE_VALUES}
    for column, kind, low, high, distinct, *_, nulls in summary:
        span = f" {low}..{high}" if low is not None and str(low) != str(high) else (f" = {low}" if low else "")
        listed = f": {', '.join(values[column])}"[:300] if column in values else ""
        out.append(f"{column} ({kind}){span[:80]}, ~{distinct} distinct, {nulls}% null{listed}")
    table.profile = "\n".join(out)
    return table


def render(con: Any, table: Table, title: str) -> str:
    """A table as a page: its shape, the column profile and the first rows."""
    head = con.execute(f'SELECT * FROM "{table.name}" LIMIT {HEAD_ROWS}').fetchall()
    out = [
        f"# {title}",
        f"table {table.name}: {table.rows} rows × {len(table.columns)} columns (query it with the sql tool)",
        "",
        "columns:",
        table.profile,
        "",
        "| " + " | ".join(table.columns) + " |",
        "|" + "---|" * len(table.columns),
    ]
    out.extend("| " + " | ".join(str(v)[:40] if v is not None else "" for v in row) + " |" for row in head)
    if table.rows > len(head):
        out.append(f"({table.rows - len(head)} more rows)")
    return "\n".join(out)
