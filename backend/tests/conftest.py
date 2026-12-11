import io
import os
import zipfile

import pymupdf
import pytest
from docx import Document

# Settings are read from the environment; tests never touch the real database.
os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("DEFAULT_TENANT_ID", "65f1a2b3c4d5e6f708192a3b")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app import models  # noqa: E402
from app.core.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.core.file_storage import LocalFileStorage, get_storage  # noqa: E402

RESUME_TEXT = [
    "Rahul Pillai",
    "rahul.pillai@example.com | +91 98765 43210",
    "Senior Software Engineer, Nimbus Cloud Systems (Mar 2022 - Present)",
    "Built Kafka pipelines in Node.js and C++ for UPI payments.",
    "Skills: React, Node.js, C#, .NET, PostgreSQL",
]


def make_pdf(lines: list[str] = RESUME_TEXT, password: str | None = None) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    y = 72
    for line in lines:
        page.insert_text((72, y), line, fontsize=11)
        y += 18
    buf = io.BytesIO()
    if password:
        doc.save(buf, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw=password)
    else:
        doc.save(buf)
    return buf.getvalue()


def make_scanned_pdf() -> bytes:
    """A page holding only an image, like a scanned resume."""
    img = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 200), False)
    img.clear_with(200)
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(page.rect, pixmap=img)
    return doc.tobytes()


def make_docx() -> bytes:
    doc = Document()
    doc.sections[0].header.paragraphs[0].text = "Rahul Pillai | rahul.pillai@example.com"
    doc.add_paragraph("Senior Software Engineer")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Nimbus Cloud Systems"
    table.cell(0, 1).text = "Mar 2022 - Present"
    table.cell(1, 0).text = "Skills"
    table.cell(1, 1).text = "C++, C#, .NET"
    doc.add_paragraph("Built Kafka pipelines for UPI payments. " * 10)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def make_zip(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buf.getvalue()


@pytest.fixture
def client(tmp_path):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    # Only the import tables: the candidate and search tables use Postgres-only types
    # (arrays, halfvec, partitions) and are checked against Postgres instead.
    import_tables = [models.IngestionRun.__table__, models.ResumeFile.__table__]
    # SQLite cannot express ON DELETE SET NULL (column); it does not enforce FKs here anyway.
    for fk in models.ResumeFile.__table__.foreign_key_constraints:
        fk.ondelete = "SET NULL"
    Base.metadata.create_all(engine, tables=import_tables)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    def db_override():
        s = session_factory()
        try:
            yield s
        finally:
            s.close()

    storage = LocalFileStorage(str(tmp_path))
    app.dependency_overrides[get_db] = db_override
    app.dependency_overrides[get_storage] = lambda: storage
    with TestClient(app) as c:
        c.storage = storage  # type: ignore[attr-defined]
        yield c
    app.dependency_overrides.clear()


def _text_picture(lines: list[str], width: int = 500, height: int = 200) -> bytes:
    """A PNG picture of text lines (no text layer), like a scan or a designed graphic."""
    doc = pymupdf.open()
    page = doc.new_page(width=width, height=height)
    y = 30
    for line in lines:
        page.insert_text((20, y), line, fontsize=12)
        y += 22
    return page.get_pixmap(dpi=200).tobytes("png")


def make_scanned_text_pdf(lines: list[str] = RESUME_TEXT) -> bytes:
    """A whole page that is only a picture of the resume text."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(page.rect, stream=_text_picture(lines, 595, 842))
    return doc.tobytes()


def make_designed_pdf() -> bytes:
    """Real text for the jobs, but the name/contact banner is a picture (like a designed resume)."""
    doc = pymupdf.open()
    page = doc.new_page()
    banner = _text_picture(["Kunal Gawai", "kunal.gawai@example.com | +91 98765 43210"], 500, 120)
    page.insert_image(pymupdf.Rect(40, 40, 555, 200), stream=banner)
    y = 240
    for line in ["Full Stack Developer, Codewave (Jun 2023 - Present)",
                 "Built React and Node.js dashboards for logistics clients.",
                 "Skills: Python, React, Node.js, PostgreSQL"]:
        page.insert_text((40, y), line, fontsize=11)
        y += 18
    return doc.tobytes()


def make_picture_docx(typed_lines: list[str], picture_lines: list[str] | None, picture_inches: float = 6.0) -> bytes:
    """A Word file with typed paragraphs and, optionally, a picture of more text."""
    from docx.shared import Inches

    doc = Document()
    for line in typed_lines:
        doc.add_paragraph(line)
    if picture_lines:
        picture = _text_picture(picture_lines, 500, 30 + 22 * len(picture_lines))
        doc.add_picture(io.BytesIO(picture), width=Inches(picture_inches))
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def make_icon_png() -> bytes:
    """A tiny picture (like a phone or email icon): must not be OCR'd."""
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 32, 32), False)
    pix.clear_with(120)
    return pix.tobytes("png")
