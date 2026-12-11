"""Text extraction from uploaded knowledge documents: pdf, docx, txt, md (Implements F-12). Pure Python."""
import io
import re
import zipfile
import xml.etree.ElementTree as ET


class ExtractError(Exception):
    pass


def extract_text(data: bytes, filename: str) -> str:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext in ("txt", "md"):
        for enc in ("utf-8", "cp1255", "latin-1"):
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                continue
    if ext == "docx":
        return _docx(data)
    if ext == "pdf":
        return _pdf(data)
    raise ExtractError(f"Unsupported file type: .{ext}")


def _docx(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            xml = z.read("word/document.xml")
    except (zipfile.BadZipFile, KeyError):
        raise ExtractError("The file is not a valid .docx document")
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    root = ET.fromstring(xml)
    paras = []
    for p in root.iter(ns + "p"):
        text = "".join(t.text or "" for t in p.iter(ns + "t"))
        if text.strip():
            paras.append(text)
    return "\n\n".join(paras)


def _pdf(data: bytes) -> str:
    from pypdf import PdfReader
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [(p.extract_text() or "") for p in reader.pages]
    except Exception as e:  # corrupt or encrypted file
        raise ExtractError(f"The PDF could not be read: {type(e).__name__}")
    return "\n\n".join(pages)


def require_text(text: str) -> str:
    text = re.sub(r"[ \t]+\n", "\n", text).strip()  # trailing spaces only: blank lines separate paragraphs
    if len(text) < 20:
        raise ExtractError("No extractable text found (scanned images are not supported)")
    return text
