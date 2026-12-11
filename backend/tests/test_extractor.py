from app.ingestion.extractor import clean_text, detect_format, extract_text

from .conftest import RESUME_TEXT, make_docx, make_pdf, make_scanned_pdf, make_zip


def test_detects_format_from_bytes_not_name():
    assert detect_format(make_pdf()) == "pdf"
    assert detect_format(make_docx()) == "docx"
    assert detect_format(make_zip({"a.pdf": make_pdf()})) == "zip"
    assert detect_format(b"hello") == "unsupported"


def test_pdf_text_keeps_every_line_and_symbols():
    result = extract_text(make_pdf())
    assert result.ok and result.format == "pdf" and result.page_count == 1
    for line in RESUME_TEXT:
        assert line in result.text
    for symbol in ("C++", "C#", ".NET", "Node.js"):
        assert symbol in result.text


def test_docx_reads_header_body_and_tables_in_order():
    result = extract_text(make_docx())
    assert result.ok and result.format == "docx"
    text = result.text
    assert text.index("rahul.pillai@example.com") < text.index("Senior Software Engineer")
    assert "Nimbus Cloud Systems | Mar 2022 - Present" in text
    assert "Skills | C++, C#, .NET" in text


def test_scanned_pdf_is_flagged_not_empty_success():
    result = extract_text(make_scanned_pdf())
    assert result.error_code == "no_text_layer"


def test_password_protected_pdf():
    assert extract_text(make_pdf(password="secret")).error_code == "password_protected"


def test_corrupt_and_empty_files():
    assert extract_text(b"%PDF-1.7 broken").error_code == "corrupt_file"
    assert extract_text(b"").error_code == "empty_file"
    assert extract_text(b"plain text").error_code == "unsupported_format"


def test_short_text_gives_warning():
    result = extract_text(make_pdf(["Only a name"]))
    assert result.ok
    assert any("Very little text" in w for w in result.warnings)


def test_clean_text_fixes_ligatures_spaces_and_blank_lines():
    assert clean_text("ﬁnance   team\r\n\n\n\n\nnext\x00 line  ") == "finance team\n\nnext line"


# ---------------------------------------------------------------- DOC / RTF

import pytest  # noqa: E402

from app.ingestion import extractor  # noqa: E402
from app.ingestion.extractor import OLE2_SIGNATURE, WORD_STREAM_NAME  # noqa: E402

# Smallest stand-in for a damaged Word file: the Office signature plus the WordDocument name.
BROKEN_DOC = OLE2_SIGNATURE + b"\x00" * 64 + WORD_STREAM_NAME + b"\x00" * 64

RTF_RESUME = (
    rb"{\rtf1\ansi\deff0{\fonttbl{\f0 Arial;}}"
    rb"\f0\fs22 Rahul Pillai\par rahul.pillai@example.com\par "
    rb"Senior Software Engineer, Nimbus Cloud Systems (Mar 2022 - Present)\par "
    rb"Built Kafka pipelines in Node.js and C++ for UPI payments.\par "
    rb"Skills: React, Node.js, C#, .NET, PostgreSQL\par }"
)


def test_detects_doc_and_rtf_from_bytes():
    assert detect_format(BROKEN_DOC) == "doc"
    assert detect_format(RTF_RESUME) == "rtf"


def test_old_excel_file_with_office_signature_is_not_a_doc():
    xls_like = OLE2_SIGNATURE + b"\x00" * 64 + "Workbook".encode("utf-16-le")
    assert detect_format(xls_like) == "unsupported"
    assert extract_text(xls_like).error_code == "unsupported_format"


def test_doc_without_libreoffice_gives_clear_error(monkeypatch):
    monkeypatch.setattr(extractor, "find_libreoffice", lambda: None)
    result = extract_text(BROKEN_DOC)
    assert result.format == "doc" and result.error_code == "converter_missing"


@pytest.mark.skipif(extractor.find_libreoffice() is None, reason="LibreOffice is not installed")
def test_rtf_is_converted_and_read_like_docx():
    result = extract_text(RTF_RESUME)
    assert result.ok and result.format == "rtf"
    for text in ("Rahul Pillai", "Nimbus Cloud Systems", "C++", "C#", ".NET", "Node.js"):
        assert text in result.text


@pytest.mark.skipif(extractor.find_libreoffice() is None, reason="LibreOffice is not installed")
def test_broken_doc_fails_cleanly():
    result = extract_text(BROKEN_DOC)
    assert result.error_code == "conversion_failed" and result.text == ""


# ---------------------------------------------------------------- OCR (RapidOCR, local, free)

from .conftest import make_designed_pdf, make_scanned_text_pdf  # noqa: E402


def test_scanned_pdf_is_read_with_ocr():
    result = extract_text(make_scanned_text_pdf())
    assert result.ok and result.format == "pdf"
    for text in ("Rahul Pillai", "rahul.pillai@example.com", "Nimbus Cloud Systems", "C++", "Node.js"):
        assert text in result.text, text
    assert any("OCR" in w and "whole page" in w for w in result.warnings)


def test_designed_pdf_keeps_its_text_and_adds_text_from_images():
    result = extract_text(make_designed_pdf())
    assert result.ok
    assert "Full Stack Developer, Codewave" in result.text  # real text layer, kept as is
    assert "kunal.gawai@example.com" in result.text  # read from the banner picture
    assert any("OCR" in w and "images" in w for w in result.warnings)


def test_normal_pdf_is_not_ocrd():
    result = extract_text(make_pdf())
    assert not any("OCR" in w for w in result.warnings)


def test_ocr_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(extractor, "ocr_enabled", lambda: False)
    assert extract_text(make_scanned_text_pdf()).error_code == "no_text_layer"


# ---------------------------------------------------------------- OCR of pictures in Word files

from .conftest import make_icon_png, make_picture_docx  # noqa: E402


def test_word_file_that_is_only_a_picture_is_read_with_ocr():
    data = make_picture_docx([], RESUME_TEXT)
    result = extract_text(data)
    assert result.ok and result.format == "docx"
    for text in ("Rahul Pillai", "rahul.pillai@example.com", "C++", "Node.js"):
        assert text in result.text, text
    assert any("whole document is a picture" in w for w in result.warnings)


def test_word_file_with_typed_text_and_a_picture_banner():
    data = make_picture_docx(
        ["Full Stack Developer, Codewave (Jun 2023 - Present)", "Built React dashboards for logistics clients. " * 5],
        ["Kunal Gawai", "kunal.gawai@example.com | +91 98765 43210"],
    )
    result = extract_text(data)
    assert "Full Stack Developer, Codewave" in result.text  # typed text kept
    assert "kunal.gawai@example.com" in result.text  # read from the picture
    assert any("some pictures hold text" in w for w in result.warnings)


def test_small_icons_in_word_files_are_not_ocrd():
    import io as _io

    from docx import Document as _Document
    from docx.shared import Inches

    doc = _Document()
    doc.add_paragraph("Rahul Pillai, Senior Software Engineer at Nimbus Cloud Systems. " * 6)
    doc.add_picture(_io.BytesIO(make_icon_png()), width=Inches(0.3))
    buf = _io.BytesIO()
    doc.save(buf)
    result = extract_text(buf.getvalue())
    assert result.ok and not any("OCR" in w for w in result.warnings)


# ---------------------------------------------------------------- hidden links

import io  # noqa: E402

import pymupdf  # noqa: E402
from docx import Document  # noqa: E402
from docx.opc.constants import RELATIONSHIP_TYPE as RT  # noqa: E402

from app.ingestion.extractor import LINKS_HEADING, add_hidden_links  # noqa: E402


def test_pdf_link_behind_a_word_is_added_to_the_text():
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), RESUME_TEXT[0] + "  |  LinkedIn  |  Email", fontsize=11)
    for line_no, line in enumerate(RESUME_TEXT[1:], start=2):
        page.insert_text((72, 72 + 14 * line_no), line, fontsize=11)
    for uri in ("https://www.linkedin.com/in/someone/", "mailto:someone@example.com", "https://www.linkedin.com/in/someone/"):
        page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(200, 60, 260, 76), "uri": uri})
    result = extract_text(doc.tobytes())
    assert result.ok
    assert result.text.endswith(f"{LINKS_HEADING}\nhttps://www.linkedin.com/in/someone/\nsomeone@example.com")


def test_docx_hyperlink_targets_are_added_to_the_text():
    doc = Document(io.BytesIO(make_docx()))
    doc.part.relate_to("https://github.com/someone", RT.HYPERLINK, is_external=True)
    buf = io.BytesIO()
    doc.save(buf)
    result = extract_text(buf.getvalue())
    assert result.ok
    assert "https://github.com/someone" in result.text.split(LINKS_HEADING)[1]


def test_hidden_links_skip_visible_internal_and_repeated_ones():
    text = "Portfolio: https://me.dev"
    assert add_hidden_links(text, ["https://me.dev/", "#page=2", "file:///c:/x", ""]) == text
    assert add_hidden_links(text, ["tel:+919999999999"]).endswith("\n+919999999999")
