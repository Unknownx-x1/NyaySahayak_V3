"""phase10: case preparation reports (threads + immutable versions)"""
revision = "0011"
down_revision = "0010"
from alembic import op
import sqlalchemy as sa

STR = sa.String(36)
_TS = [sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
       sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False)]


def upgrade():
    op.create_table(
        "case_reports",
        sa.Column("id", STR, primary_key=True),
        sa.Column("organization_id", STR, nullable=False, index=True),
        sa.Column("case_id", STR, sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("report_type", sa.String(40), nullable=False, server_default="full_preparation", index=True),
        sa.Column("title", sa.String(300), nullable=False, server_default=""),
        sa.Column("status", sa.String(20), nullable=False, server_default="DRAFT", index=True),
        sa.Column("latest_version_number", sa.Integer, nullable=False, server_default="0"),
        sa.Column("stale", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("error_message", sa.Text, nullable=False, server_default=""),
        sa.Column("created_by", STR, sa.ForeignKey("users.id"), nullable=True),
        *_TS,
    )
    op.create_table(
        "report_versions",
        sa.Column("id", STR, primary_key=True),
        sa.Column("report_id", STR, sa.ForeignKey("case_reports.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("organization_id", STR, nullable=False, index=True),
        sa.Column("case_id", STR, sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("version_number", sa.Integer, nullable=False, index=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="GENERATING", index=True),
        sa.Column("config", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("config_hash", sa.String(64), nullable=False, server_default="", index=True),
        sa.Column("source_fingerprint", sa.String(64), nullable=False, server_default=""),
        sa.Column("snapshot", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("section_order", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("pdf_key", sa.String(500), nullable=False, server_default=""),
        sa.Column("docx_key", sa.String(500), nullable=False, server_default=""),
        sa.Column("pdf_sha256", sa.String(64), nullable=False, server_default=""),
        sa.Column("docx_sha256", sa.String(64), nullable=False, server_default=""),
        sa.Column("pdf_pages", sa.Integer, nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text, nullable=False, server_default=""),
        sa.Column("generated_by", STR, sa.ForeignKey("users.id"), nullable=True),
        *_TS,
    )


def downgrade():
    op.drop_table("report_versions")
    op.drop_table("case_reports")
