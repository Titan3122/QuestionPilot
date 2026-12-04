"""Questionnaire workbook reading and writing with openpyxl (Implements F-23, F-32)."""
import io

from openpyxl import load_workbook

from .config import MAX_QUESTIONS
from .errors import bad_request

QUESTION_HINTS = ("question", "requirement", "control", "description", "query", "item", "prompt")
ANSWER_HINTS = ("answer", "response", "reply", "comment", "vendor")


def load(data: bytes, read_only=True):
    try:
        return load_workbook(io.BytesIO(data), read_only=read_only, data_only=True)
    except Exception:
        raise bad_request("The file is not a valid .xlsx workbook")


def _cell_text(v) -> str:
    return "" if v is None else str(v).strip()


def preview(data: bytes, sheet=None, header_row=None) -> dict:
    wb = load(data)
    sheets = wb.sheetnames
    if sheet is None:
        sheet = max(sheets, key=lambda s: wb[s].max_row or 0)
    if sheet not in sheets:
        raise bad_request(f"Sheet '{sheet}' does not exist", sheets=sheets)
    rows = [[_cell_text(c) for c in r] for r in wb[sheet].iter_rows(min_row=1, max_row=min(wb[sheet].max_row or 1, 600), values_only=True)]
    if not rows or not any(any(r) for r in rows):
        raise bad_request("The sheet is empty")
    if header_row is None:
        header_row = detect_header(rows)
    width = max(len(r) for r in rows)
    headers = (rows[header_row - 1] + [""] * width)[:width] if header_row <= len(rows) else [""] * width
    columns = [{"index": i + 1, "header": h or f"Column {i + 1}"} for i, h in enumerate(headers)]
    q = guess_question_column(headers, rows[header_row:])
    a = guess_answer_column(headers, q)
    questions = [r[q - 1].strip() for r in rows[header_row:] if len(r) >= q and len(r[q - 1].strip()) >= 3]
    return {"sheets": sheets, "sheet": sheet, "header_row": header_row, "columns": columns, "question_column": q,
            "answer_column": a, "question_count": len(questions), "sample": questions[:5]}


def detect_header(rows) -> int:
    for i, r in enumerate(rows[:10], 1):
        filled = [c for c in r if c]
        if len(filled) >= 2 and all(not c.replace(".", "").isdigit() for c in filled):
            return i
    return 1


def guess_question_column(headers, body) -> int:
    for i, h in enumerate(headers, 1):
        if any(k in h.lower() for k in QUESTION_HINTS):
            return i
    best, best_len = 1, -1.0  # otherwise the column with the longest average text
    for i in range(len(headers)):
        vals = [r[i] for r in body[:50] if len(r) > i and r[i]]
        avg = sum(len(v) for v in vals) / len(vals) if vals else 0
        if avg > best_len:
            best, best_len = i + 1, avg
    return best


def guess_answer_column(headers, q):
    for i, h in enumerate(headers, 1):
        if i != q and any(k in h.lower() for k in ANSWER_HINTS):
            return i
    return None


def read_questions(data: bytes, sheet: str, header_row: int, qcol: int) -> list:
    """Return [(row_number, text)] for every non-empty question cell below the header."""
    wb = load(data)
    if sheet not in wb.sheetnames:
        raise bad_request(f"Sheet '{sheet}' does not exist")
    out = []
    for n, r in enumerate(wb[sheet].iter_rows(min_row=header_row + 1, values_only=True), header_row + 1):
        text = _cell_text(r[qcol - 1]) if len(r) >= qcol else ""
        if len(text) >= 3:
            out.append((n, text[:2000]))
    if not out:
        raise bad_request(f"No text found in column {qcol}", column=qcol)
    if len(out) > MAX_QUESTIONS:
        raise bad_request(f"The sheet has {len(out)} questions; the maximum is {MAX_QUESTIONS}")
    return out


def write_answers(data: bytes, sheet: str, header_row: int, answer_col, answers: dict) -> bytes:
    """Write answers (row -> text) into a copy of the workbook. Text is stored as a string, never as a formula."""
    wb = load_workbook(io.BytesIO(data))
    ws = wb[sheet]
    if not answer_col:
        answer_col = (ws.max_column or 0) + 1
        ws.cell(header_row, answer_col, "Answer")
        ws.column_dimensions[ws.cell(header_row, answer_col).column_letter].width = 80
    for row, text in answers.items():
        c = ws.cell(row, answer_col)
        c.value = text
        c.data_type = "s"
        c.alignment = c.alignment.copy(wrap_text=True, vertical="top")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
