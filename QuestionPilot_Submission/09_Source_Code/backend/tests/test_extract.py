import io
import zipfile

import pytest

from common.extract import ExtractError, extract_text, require_text


def make_docx(paragraphs):
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    xml = f'<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


def test_txt_and_md_with_fallback_encoding():
    assert extract_text("héllo".encode("utf-8"), "a.txt") == "héllo"
    assert extract_text("שלום".encode("cp1255"), "a.md") == "שלום"


def test_docx_paragraphs():
    assert extract_text(make_docx(["First", "Second"]), "x.docx") == "First\n\nSecond"


def test_invalid_docx_and_pdf_raise_extract_error():
    with pytest.raises(ExtractError):
        extract_text(b"not a zip", "x.docx")
    with pytest.raises(ExtractError):
        extract_text(b"%PDF-1.4 garbage", "x.pdf")


def test_unsupported_type():
    with pytest.raises(ExtractError):
        extract_text(b"x", "x.exe")


def test_require_text_rejects_empty_scans():
    with pytest.raises(ExtractError):
        require_text("  \n ")
    assert require_text("This is a long enough sentence.") == "This is a long enough sentence."
