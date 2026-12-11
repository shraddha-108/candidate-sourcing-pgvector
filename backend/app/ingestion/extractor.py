"""Turns resume files (PDF, DOCX, DOC, RTF) into plain text, with quality warnings.

DOC and RTF are first converted to DOCX with LibreOffice (section below). Text inside
pictures is read with OCR (RapidOCR, last section of this file).

The file type is detected from the bytes, never trusted from the extension.
Problems that make a file unusable return an error_code (see
models/resume_file.ERROR_MESSAGES); smaller issues become warnings that the
Import page shows for a person to check.
"""

import io
import logging
import re
import shutil
import subprocess
import tempfile
import unicodedata
import zipfile
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Literal

import pymupdf

from app.core.config import get_settings
from docx import Document
from docx.document import Document as DocxDocument
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

FileFormat = Literal["pdf", "docx", "doc", "rtf", "zip", "unsupported"]

# Formats a resume may be in. DOC and RTF need LibreOffice.
RESUME_FORMATS = ("pdf", "docx", "doc", "rtf")
OLE2_SIGNATURE = bytes.fromhex("d0cf11e0a1b11ae1")  # old Office container: .doc, .xls, .ppt
WORD_STREAM_NAME = "WordDocument".encode("utf-16-le")  # present only in Word .doc files


SHORT_TEXT_CHARS = 300  # a real resume is longer than this


@dataclass
class TextExtractionResult:
    format: FileFormat
    text: str = ""
    page_count: int | None = None
    warnings: list[str] = field(default_factory=list)
    error_code: str | None = None

    @property
    def char_count(self) -> int:
        return len(self.text)

    @property
    def ok(self) -> bool:
        return self.error_code is None


def detect_format(data: bytes) -> FileFormat:
    """PDF, DOCX, DOC, RTF or a ZIP of resumes, judged by content, never by file name."""
    # ZIP first: a ZIP that stores a PDF uncompressed also contains "%PDF-" near its start.
    if data[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                names = set(zf.namelist())
        except zipfile.BadZipFile:
            return "unsupported"
        return "docx" if "word/document.xml" in names else "zip"
    if data[:8] == OLE2_SIGNATURE:
        # The same container holds old Excel/PowerPoint files; only Word ones have a
        # "WordDocument" stream (its name is stored in UTF-16 in the directory).
        return "doc" if WORD_STREAM_NAME in data else "unsupported"
    if data.lstrip()[:5] == b"{\\rtf":  # also catches RTF files saved with a .doc name
        return "rtf"
    # The PDF header may follow a few junk bytes (allowed by readers within the first 1 KB).
    if b"%PDF-" in data[:1024]:
        return "pdf"
    return "unsupported"


def extract_text(data: bytes) -> TextExtractionResult:
    if not data:
        return TextExtractionResult(format="unsupported", error_code="empty_file")
    fmt = detect_format(data)
    if fmt == "pdf":
        return _extract_pdf(data)
    if fmt == "docx":
        return _extract_docx(data)
    if fmt in ("doc", "rtf"):
        return _extract_via_docx_conversion(data, fmt)
    return TextExtractionResult(format=fmt, error_code="unsupported_format")


def _extract_via_docx_conversion(data: bytes, fmt: FileFormat) -> TextExtractionResult:
    """DOC / RTF: LibreOffice converts to DOCX, then the normal DOCX reader runs."""
    try:
        docx_bytes = convert_to_docx(data, f".{fmt}")
    except ConversionError as e:
        return TextExtractionResult(format=fmt, error_code=e.code)
    result = _extract_docx(docx_bytes)
    result.format = fmt
    if result.error_code == "corrupt_file":
        result.error_code = "conversion_failed"
    # A damaged file can "convert" into raw bytes shown as symbols; that is not a resume.
    elif result.ok and _looks_like_garbage(result.text):
        result.error_code = "conversion_failed"
        result.text = ""
    return result


def _looks_like_garbage(text: str) -> bool:
    """True when the text is not readable prose: more than 5% unreadable characters
    (replacement marks, control or private-use symbols), or fewer than 40% letters.
    Real resumes are mostly letters (typically 60-80%), even with dates and bullets."""
    visible = [ch for ch in text if not ch.isspace()]
    if not visible:
        return False
    unreadable = sum(1 for ch in visible if ch == "�" or unicodedata.category(ch) in ("Cc", "Co", "Cs", "Cn"))
    letters = sum(1 for ch in visible if ch.isalpha())
    return unreadable / len(visible) > 0.05 or letters / len(visible) < 0.40


# ---------------------------------------------------------------- PDF


def _extract_pdf(data: bytes) -> TextExtractionResult:
    result = TextExtractionResult(format="pdf")
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        result.error_code = "corrupt_file"
        return result

    with doc:
        if doc.needs_pass:
            result.error_code = "password_protected"
            return result

        result.page_count = doc.page_count
        pages: list[str] = []
        unread_pages: list[int] = []  # pages that need OCR but did not get it
        ocr_pages: list[str] = []
        ocr_budget = MAX_OCR_PAGES
        link_uris: list[str] = []
        for number, page in enumerate(doc, start=1):
            link_uris.extend(link.get("uri", "") for link in page.get_links())
            page_text = page.get_text("text")
            mode = plan_page(page, page_text)
            if mode and ocr_enabled() and ocr_budget > 0:
                ocr_budget -= 1
                page_ocr = ocr_page(page, mode, page_text)
                if page_ocr.lines:
                    # Scanned page: OCR text replaces the (empty) text layer.
                    # Designed page: text read from its images is added after the page's own text.
                    ocr_text = "\n".join(page_ocr.lines)
                    page_text = ocr_text if mode == "full_page" else f"{page_text}\n{ocr_text}"
                    ocr_pages.append(f"{number} ({'whole page' if mode == 'full_page' else 'images'})")
                elif mode == "full_page":
                    unread_pages.append(number)
            elif mode == "full_page":
                unread_pages.append(number)
            pages.append(page_text)

    result.text = clean_text("\n\n".join(pages))
    if result.text:
        result.text = add_hidden_links(result.text, link_uris)

    if ocr_pages:
        result.warnings.append(f"Text read from images with OCR on page {', '.join(ocr_pages)}; please check it")
    if result.page_count and len(unread_pages) == result.page_count:
        result.error_code = "no_text_layer"
        return result
    if unread_pages:
        result.warnings.append(f"Page(s) {', '.join(map(str, unread_pages))} look scanned and could not be read")
    _common_warnings(result)
    return result


# ---------------------------------------------------------------- DOCX


def _extract_docx(data: bytes) -> TextExtractionResult:
    result = TextExtractionResult(format="docx")
    try:
        doc = Document(io.BytesIO(data))
    except Exception:
        result.error_code = "corrupt_file"
        return result

    parts: list[str] = []

    # Headers often hold the name and contact details.
    seen_header_lines: set[str] = set()
    for section in doc.sections:
        for part in (section.header, section.first_page_header):
            if part.is_linked_to_previous:
                continue
            for line in _block_lines(part.iter_inner_content()):
                if line not in seen_header_lines:
                    seen_header_lines.add(line)
                    parts.append(line)

    # Body: paragraphs and tables in document order.
    parts.extend(_block_lines(doc.iter_inner_content()))

    # Text boxes (common in designed resumes) are not part of the paragraph flow.
    # Word stores each box twice (modern + fallback), so repeated lines are removed.
    box_lines = []
    for box in doc.element.body.iter(qn("w:txbxContent")):
        for p in box.iter(qn("w:p")):
            line = "".join(t.text or "" for t in p.iter(qn("w:t"))).strip()
            if line:
                box_lines.append(line)
    box_lines = list(dict.fromkeys(box_lines))
    if box_lines:
        result.warnings.append(f"{len(box_lines)} line(s) came from text boxes; check their position in the text")
        parts.extend(box_lines)

    # Pictures holding text (a pasted scan, a screenshot, a designed banner).
    if ocr_enabled():
        typed_text = "\n".join(parts)
        pictures = ocr_docx_pictures(doc, typed_text)
        if pictures.lines:
            parts.extend(pictures.lines)
            where = "the whole document is a picture" if len(typed_text.strip()) < 50 else "some pictures hold text"
            result.warnings.append(f"Text read from {pictures.pictures_read} picture(s) with OCR ({where}); please check it")
        if pictures.pictures_unreadable:
            result.warnings.append(
                f"{pictures.pictures_unreadable} picture(s) in an old Windows drawing format could not be checked for text"
            )

    result.text = clean_text("\n".join(parts))
    if result.text:
        # Hyperlink targets of the body, headers and footers (each part keeps its own).
        link_uris = [
            rel.target_ref
            for part in doc.part.package.iter_parts()
            for rel in part.rels.values()
            if rel.is_external and rel.reltype.endswith("/hyperlink")
        ]
        result.text = add_hidden_links(result.text, link_uris)
    _common_warnings(result)
    return result


def _block_lines(blocks) -> list[str]:
    lines: list[str] = []
    for block in blocks:
        if isinstance(block, Paragraph):
            if block.text.strip():
                lines.append(block.text)
        elif isinstance(block, Table):
            lines.extend(_table_lines(block))
    return lines


def _table_lines(table: Table) -> list[str]:
    """One line per table row, cells joined with ' | '. Merged cells appear once."""
    lines = []
    for row in table.rows:
        seen = set()
        cells = []
        for cell in row.cells:
            if id(cell._tc) in seen:
                continue
            seen.add(id(cell._tc))
            text = " ".join(p.text for p in cell.paragraphs if p.text.strip())
            for inner in cell.tables:  # tables inside a cell
                text += " " + " ".join(_table_lines(inner))
            if text.strip():
                cells.append(text.strip())
        if cells:
            lines.append(" | ".join(cells))
    return lines


# ---------------------------------------------------------------- DOC / RTF conversion (LibreOffice)
# Old Word (.doc) and RTF files are converted to .docx and read by the DOCX reader.
# LibreOffice runs headless in a throw-away folder with its own profile (parallel runs do
# not clash) and a time limit (a broken file cannot hang the worker).

CONVERSION_TIMEOUT_SECONDS = 60

# Force LibreOffice's Word / RTF reader. Without this, a damaged file is silently
# opened as plain text and "converted" into raw bytes.
INPUT_FILTERS = {".doc": "MS Word 97", ".rtf": "Rich Text Format"}

_WINDOWS_PATHS = (
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
)


class ConversionError(Exception):
    """The file could not be converted. `code` is an error code from models/resume_file.ERROR_MESSAGES."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code


@lru_cache
def find_libreoffice() -> str | None:
    """LIBREOFFICE_PATH from settings, else soffice on PATH, else the usual Windows folders."""
    configured = get_settings().libreoffice_path
    if configured:
        return configured if Path(configured).is_file() else None
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    return next((p for p in _WINDOWS_PATHS if Path(p).is_file()), None)


def convert_to_docx(data: bytes, source_extension: str) -> bytes:
    """Return the .docx bytes for a .doc or .rtf file. Raises ConversionError."""
    soffice = find_libreoffice()
    if soffice is None:
        raise ConversionError("converter_missing", "LibreOffice is not installed on this server")

    with tempfile.TemporaryDirectory(prefix="resume_convert_") as tmp:
        tmp_path = Path(tmp)
        source = tmp_path / f"resume{source_extension}"
        source.write_bytes(data)
        profile = (tmp_path / "profile").as_uri()  # separate profile: parallel runs do not clash
        command = [
            soffice,
            f"-env:UserInstallation={profile}",
            "--headless", "--norestore", "--nologo", "--nodefault", "--nolockcheck",
            f"--infilter={INPUT_FILTERS[source_extension]}",
            "--convert-to", "docx",
            "--outdir", str(tmp_path / "out"),
            str(source),
        ]
        try:
            subprocess.run(command, capture_output=True, timeout=CONVERSION_TIMEOUT_SECONDS, check=False)
        except subprocess.TimeoutExpired as e:
            raise ConversionError("conversion_failed", "LibreOffice took too long to convert the file") from e

        converted = tmp_path / "out" / "resume.docx"
        if not converted.is_file() or converted.stat().st_size == 0:
            raise ConversionError("conversion_failed", "LibreOffice could not convert the file")
        return converted.read_bytes()


# ---------------------------------------------------------------- shared

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SPACES = re.compile(r"[ \t ]+")
_BLANK_LINES = re.compile(r"\n{3,}")


def clean_text(text: str) -> str:
    # NFKC turns ligatures (ﬁ → fi) and full-width characters into plain ones.
    text = unicodedata.normalize("NFKC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL.sub("", text)
    lines = [_SPACES.sub(" ", line).strip() for line in text.split("\n")]
    return _BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()


LINKS_HEADING = "Links in the document:"


def add_hidden_links(text: str, uris: list[str]) -> str:
    """Resumes often show only the word "LinkedIn" or "GitHub" with the address behind it as
    a clickable link, so the text alone has no URL. The link targets are added at the end so
    the AI can see them. mailto:/tel: links are added as plain email/phone; duplicates and
    addresses already visible in the text are skipped."""
    lines: list[str] = []
    for uri in uris:
        uri = (uri or "").strip()
        lower = uri.lower()
        if lower.startswith(("mailto:", "tel:")):
            uri = uri.split(":", 1)[1].split("?", 1)[0].strip()
        elif not lower.startswith(("http://", "https://", "www.")):
            continue  # internal jumps, file links, javascript: ...
        if uri and uri not in lines and uri.lower().rstrip("/") not in text.lower():
            lines.append(uri)
    if not lines:
        return text
    return f"{text}\n\n{LINKS_HEADING}\n" + "\n".join(lines)


def _common_warnings(result: TextExtractionResult) -> None:
    if result.char_count == 0:
        result.error_code = "no_text_layer" if result.format == "pdf" else "nothing_extracted"
        return
    if result.char_count < SHORT_TEXT_CHARS:
        result.warnings.append(f"Very little text ({result.char_count} characters)")
    broken = result.text.count("�")
    if broken > 5:
        result.warnings.append(f"{broken} unreadable characters; the PDF font may not map to real letters")


# ---------------------------------------------------------------- OCR: text inside pictures
#
# RapidOCR (PaddleOCR's PP-OCRv6 models on onnxruntime; free, runs on our own server,
# nothing is sent outside). Used for:
#   * PDF scanned pages (images, almost no text layer): the whole page is read
#   * PDF designed pages (real text + large images holding text): only those images are read
#   * pictures inside Word files (.docx; .doc/.rtf after conversion): large pictures are read
# Small pictures (icons, logos, photos) are skipped; text already in the document is not added twice.

MIN_CONFIDENCE = 0.6  # OCR lines below this confidence are dropped


@lru_cache
def _ocr_engine():
    from rapidocr import RapidOCR  # imported lazily: loading the models takes a moment

    engine = RapidOCR()
    # RapidOCR logs every model load at INFO; keep only its warnings and errors.
    logger = logging.getLogger("RapidOCR")
    logger.setLevel(logging.WARNING)
    for handler in logger.handlers:
        handler.setLevel(logging.WARNING)
    return engine


def ocr_enabled() -> bool:
    return get_settings().ocr_enabled


def ocr_picture(picture: bytes) -> list[str]:
    """Text lines in a picture (PNG, JPEG, ...), top to bottom, low-confidence lines removed."""
    result = _ocr_engine()(picture)
    if result.txts is None:
        return []
    return [t.strip() for t, s in zip(result.txts, result.scores) if t.strip() and float(s) >= MIN_CONFIDENCE]


def _ocr_key(text: str) -> str:
    """Lower-case, single spaces: used to skip OCR lines that are already in the real text."""
    return " ".join(text.lower().split())


def _new_lines_only(lines: list[str], known_text: str) -> list[str]:
    """OCR lines that are not already part of the document's real text (no duplicates)."""
    known = _ocr_key(known_text)
    out: list[str] = []
    for line in lines:
        n = _ocr_key(line)
        if n and n not in known:
            out.append(line)
            known += " " + n
    return out


# PDF pages

SCANNED_PAGE_MAX_CHARS = 50  # a page with images and fewer characters is treated as scanned
IMAGE_AREA_SHARE = 0.05  # an image covering at least this share of the page is read
#                          (a candidate photo is usually 2-3%; a name/contact banner 10-20%)
MIN_IMAGE_SIDE_PT = 40  # ignore icons smaller than this (points; 72 pt = 1 inch)
MAX_OCR_PAGES = 10  # never OCR more pages than this per file


@dataclass
class PageOcr:
    page_number: int
    mode: str  # "full_page" | "image_areas"
    lines: list[str] = field(default_factory=list)


def _large_image_areas(page: pymupdf.Page) -> list[pymupdf.Rect]:
    """Images big enough to hold text (each judged on its own size)."""
    page_area = page.rect.width * page.rect.height
    areas = []
    for info in page.get_image_info():
        rect = pymupdf.Rect(info["bbox"]) & page.rect
        if rect.is_empty or rect.width < MIN_IMAGE_SIDE_PT or rect.height < MIN_IMAGE_SIDE_PT:
            continue
        if rect.width * rect.height >= IMAGE_AREA_SHARE * page_area:
            areas.append(rect)
    return areas


def plan_page(page: pymupdf.Page, page_text: str) -> str | None:
    """Which OCR, if any, a page needs: "full_page", "image_areas" or None."""
    if not _large_image_areas(page):
        return None
    return "full_page" if len(page_text.strip()) < SCANNED_PAGE_MAX_CHARS else "image_areas"


def ocr_page(page: pymupdf.Page, mode: str, page_text: str = "") -> PageOcr:
    dpi = get_settings().ocr_dpi
    result = PageOcr(page_number=page.number + 1, mode=mode)
    if mode == "full_page":
        result.lines = ocr_picture(page.get_pixmap(dpi=dpi).tobytes("png"))
        return result
    # Image areas: the rendered area also shows any real text drawn on top of the image
    # (e.g. a coloured background), so lines already in the page's text are skipped.
    lines: list[str] = []
    for area in _large_image_areas(page):
        lines.extend(ocr_picture(page.get_pixmap(dpi=dpi, clip=area).tobytes("png")))
    result.lines = _new_lines_only(lines, page_text)
    return result


# Pictures in Word files

MIN_PICTURE_WIDTH_PX = 300  # narrower pictures are icons or logos
MIN_PICTURE_HEIGHT_PX = 60  # flatter pictures are lines or dividers
MAX_PICTURES = 10  # never OCR more pictures than this per file


@dataclass
class DocxOcr:
    lines: list[str] = field(default_factory=list)
    pictures_read: int = 0
    pictures_unreadable: int = 0  # formats that could not be opened (EMF/WMF)


def _docx_pictures(doc: DocxDocument) -> list[bytes]:
    """Every distinct picture in the body, headers and footers, in the order Word stores them."""
    parts = [doc.part]
    for section in doc.sections:
        for hf in (section.header, section.first_page_header, section.even_page_header,
                   section.footer, section.first_page_footer, section.even_page_footer):
            if not hf.is_linked_to_previous:
                parts.append(hf.part)
    seen: set[str] = set()
    pictures: list[bytes] = []
    for part in parts:
        for rel in part.rels.values():
            if "image" not in rel.reltype or rel.is_external:
                continue
            target = rel.target_part
            if target.partname in seen:
                continue
            seen.add(target.partname)
            pictures.append(target.blob)
    return pictures


def _picture_size(picture: bytes) -> tuple[int, int] | None:
    """Pixel size, or None when the format cannot be opened (e.g. EMF/WMF)."""
    try:
        pix = pymupdf.Pixmap(picture)
    except Exception:
        return None
    return pix.width, pix.height


def ocr_docx_pictures(doc: DocxDocument, document_text: str) -> DocxOcr:
    result = DocxOcr()
    lines: list[str] = []
    for picture in _docx_pictures(doc):
        if result.pictures_read >= MAX_PICTURES:
            break
        size = _picture_size(picture)
        if size is None:
            result.pictures_unreadable += 1
            continue
        width, height = size
        if width < MIN_PICTURE_WIDTH_PX or height < MIN_PICTURE_HEIGHT_PX:
            continue
        lines.extend(ocr_picture(picture))
        result.pictures_read += 1
    # A picture may repeat text that is also typed in the document: keep only new lines.
    result.lines = _new_lines_only(lines, document_text)
    return result
