"""The synthetic companies behave as designed: Northwind's documents answer some of Helios's questions, not all."""
import csv
import io
import os

import pytest
from openpyxl import load_workbook

from common import extract, rag, workbook

DEMO = os.path.join(os.path.dirname(__file__), "..", "..", "demo_data")
DOCS = os.path.join(DEMO, "northwind_docs")
Q = os.path.join(DEMO, "helios_questionnaire")


@pytest.fixture(scope="module")
def corpus():
    texts = {}
    for f in sorted(os.listdir(DOCS)):
        texts[f] = extract.require_text(extract.extract_text(open(os.path.join(DOCS, f), "rb").read(), f))
    return texts


@pytest.fixture(scope="module")
def expected():
    return list(csv.DictReader(open(os.path.join(Q, "expected_outcomes.csv"), encoding="utf-8")))


def test_all_northwind_documents_can_be_ingested(corpus):
    assert len(corpus) >= 6
    assert {os.path.splitext(f)[1] for f in corpus} >= {".docx", ".md", ".txt", ".pdf"}  # every supported type is exercised
    for name, text in corpus.items():
        assert len(rag.chunk_text(text)) >= 1, name


def test_questionnaire_is_detected_correctly():
    data = open(os.path.join(Q, "Helios_Vendor_Security_Questionnaire.xlsx"), "rb").read()
    p = workbook.preview(data)
    assert p["sheet"] == "Security Questionnaire" and p["header_row"] == 2   # the Instructions sheet is ignored
    assert (p["question_column"], p["answer_column"]) == (3, 4) and p["question_count"] == 40


def test_questions_match_expected_outcomes_file(expected):
    data = open(os.path.join(Q, "Helios_Vendor_Security_Questionnaire.xlsx"), "rb").read()
    rows = workbook.read_questions(data, "Security Questionnaire", 2, 3)
    assert [t for _, t in rows] == [e["question"] for e in expected]


def test_mix_of_clear_partial_and_uncovered_questions(expected):
    counts = {k: sum(e["expected_coverage"] == k for e in expected) for k in ("CLEAR", "PARTIAL", "NOT_COVERED")}
    assert counts["CLEAR"] >= 20 and counts["PARTIAL"] >= 5 and counts["NOT_COVERED"] >= 8


def test_clear_questions_have_their_evidence_in_the_documents(expected, corpus):
    blob = " ".join(corpus.values()).lower()
    for e in expected:
        if e["expected_coverage"] == "CLEAR":
            assert e["evidence_or_note"].lower() in blob, e["question"]


def test_uncovered_questions_have_no_evidence_in_the_documents(expected, corpus):
    blob = " ".join(corpus.values()).lower()
    for e in expected:
        if e["expected_coverage"] == "NOT_COVERED":
            assert e["evidence_or_note"].lower() not in blob, f"documents unexpectedly mention '{e['evidence_or_note']}'"


def test_v2_policy_changes_the_log_retention_fact():
    v1 = extract.extract_text(open(os.path.join(DOCS, "Information_Security_Policy.docx"), "rb").read(), "x.docx")
    v2 = extract.extract_text(open(os.path.join(DEMO, "northwind_docs_v2", "Information_Security_Policy.docx"), "rb").read(), "x.docx")
    assert "retained for 90 days" in v1 and "retained for 180 days" in v2 and v1 != v2
