"""Accept .doc and .rtf resumes: widen resume_files.detected_format.

Old Word (.doc) and RTF files are converted to DOCX with LibreOffice before
their text is read, so they are stored as their own formats.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-09
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("resume_files_format_chk", "resume_files", type_="check")
    op.create_check_constraint(
        "resume_files_format_chk",
        "resume_files",
        "detected_format IS NULL OR detected_format IN ('pdf', 'docx', 'doc', 'rtf', 'unsupported')",
    )


def downgrade() -> None:
    op.drop_constraint("resume_files_format_chk", "resume_files", type_="check")
    op.create_check_constraint(
        "resume_files_format_chk",
        "resume_files",
        "detected_format IS NULL OR detected_format IN ('pdf', 'docx', 'unsupported')",
    )
