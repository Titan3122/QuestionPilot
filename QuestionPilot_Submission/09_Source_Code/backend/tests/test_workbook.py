import io

import pytest
from openpyxl import Workbook, load_workbook

from common import workbook
from common.errors import ApiError


def make_xlsx(rows, extra_sheet=True, title="Questions"):
    wb = Workbook()
    ws = wb.active
    ws.title = title
    for r in rows:
        ws.append(r)
    if extra_sheet:
        wb.create_sheet("Notes").append(["only a note"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


ROWS = [["Vendor assessment"], ["Ref", "Domain", "Question", "Vendor Response"], ["1", "Sec", "Do you encrypt data at rest?", None], ["2", "Sec", "Do you use MFA?", None], ["3", "Sec", "", None]]


def test_preview_detects_sheet_header_and_columns():
    p = workbook.preview(make_xlsx(ROWS))
    assert p["sheet"] == "Questions" and p["header_row"] == 2
    assert p["question_column"] == 3 and p["answer_column"] == 4
    assert p["question_count"] == 2 and p["sample"][0].startswith("Do you encrypt")


def test_preview_with_explicit_sheet_and_unknown_sheet():
    assert workbook.preview(make_xlsx(ROWS), "Questions")["sheet"] == "Questions"
    with pytest.raises(ApiError) as e:
        workbook.preview(make_xlsx(ROWS), "Nope")
    assert e.value.status == 400


def test_invalid_file_and_empty_sheet():
    with pytest.raises(ApiError):
        workbook.preview(b"not an xlsx")
    with pytest.raises(ApiError):
        workbook.preview(make_xlsx([[]], extra_sheet=False))


def test_read_questions_skips_empty_and_validates_column():
    data = make_xlsx(ROWS)
    assert workbook.read_questions(data, "Questions", 2, 3) == [(3, "Do you encrypt data at rest?"), (4, "Do you use MFA?")]
    with pytest.raises(ApiError) as e:
        workbook.read_questions(data, "Questions", 2, 4)  # the answer column is empty
    assert "No text found in column 4" in e.value.message


def test_question_limit(monkeypatch):
    monkeypatch.setattr(workbook, "MAX_QUESTIONS", 2)
    data = make_xlsx([["Question"]] + [[f"Question number {i}"] for i in range(5)])
    with pytest.raises(ApiError) as e:
        workbook.read_questions(data, "Questions", 1, 1)
    assert "maximum is 2" in e.value.message


def test_write_answers_into_existing_column_and_never_as_formula():
    out = workbook.write_answers(make_xlsx(ROWS), "Questions", 2, 4, {3: "=HYPERLINK(\"http://evil\",\"x\")", 4: "Yes, MFA is required."})
    ws = load_workbook(io.BytesIO(out))["Questions"]
    assert ws["D3"].data_type == "s" and ws["D3"].value.startswith("=HYPERLINK")
    assert ws["D4"].value == "Yes, MFA is required." and ws["C3"].value == "Do you encrypt data at rest?"


def test_write_answers_appends_column_when_none_given():
    out = workbook.write_answers(make_xlsx([["Question"], ["What is 2+2 in your policy?"]]), "Questions", 1, None, {2: "Four"})
    ws = load_workbook(io.BytesIO(out))["Questions"]
    assert ws["B1"].value == "Answer" and ws["B2"].value == "Four"
