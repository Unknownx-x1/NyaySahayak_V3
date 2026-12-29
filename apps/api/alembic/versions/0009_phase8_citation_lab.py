"""phase8: citation lab (checks, items, dimension results, reviews, versions)"""
revision = "0009"
down_revision = "0008"
from alembic import op
import sqlalchemy as sa

STR = sa.String(36)

_TS = [sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
       sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False)]


def upgrade():
    op.create_table(
        "citation_checks",
        sa.Column("id", STR, primary_key=True),
        sa.Column("organization_id", STR, nullable=False, index=True),
        sa.Column("case_id", STR, sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=True, index=True),
        sa.Column("user_id", STR, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_kind", sa.String(20), nullable=False, server_default="manual", index=True),
        sa.Column("submitted_text", sa.Text, nullable=False, server_default=""),
        sa.Column("parsed", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("supplied_proposition", sa.Text, nullable=False, server_default=""),
        sa.Column("supplied_quotation", sa.Text, nullable=False, server_default=""),
        sa.Column("authority_kind", sa.String(20), nullable=False, server_default="judgment", index=True),
        sa.Column("report_id", STR, sa.ForeignKey("legal_research_reports.id"), nullable=True, index=True),
        sa.Column("document_id", STR, sa.ForeignKey("documents.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("overall_status", sa.String(30), nullable=False, server_default="PENDING_REVIEW", index=True),
        sa.Column("review_status", sa.String(20), nullable=False, server_default="PENDING_REVIEW", index=True),
        sa.Column("fixture_backed", sa.Boolean, nullable=False, server_default="false", index=True),
        sa.Column("snapshots", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("version_number", sa.Integer, nullable=False, server_default="1"),
        *_TS,
    )
    op.create_table(
        "citation_check_items",
        sa.Column("id", STR, primary_key=True),
        sa.Column("check_id", STR, sa.ForeignKey("citation_checks.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("item_index", sa.Integer, nullable=False, server_default="0"),
        sa.Column("char_start", sa.Integer, nullable=True),
        sa.Column("char_end", sa.Integer, nullable=True),
        sa.Column("page_number", sa.Integer, nullable=True),
        sa.Column("submitted_quote", sa.Text, nullable=False, server_default=""),
        sa.Column("parsed", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("authority_kind", sa.String(20), nullable=False, server_default="judgment"),
        sa.Column("authority_id", STR, nullable=True, index=True),
        sa.Column("overall_status", sa.String(30), nullable=False, server_default="PENDING_REVIEW", index=True),
        sa.Column("review_status", sa.String(20), nullable=False, server_default="PENDING_REVIEW", index=True),
        *_TS,
    )
    op.create_table(
        "citation_dimension_results",
        sa.Column("id", STR, primary_key=True),
        sa.Column("check_id", STR, sa.ForeignKey("citation_checks.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("item_id", STR, sa.ForeignKey("citation_check_items.id", ondelete="CASCADE"), nullable=True, index=True),
        sa.Column("version_number", sa.Integer, nullable=False, server_default="1", index=True),
        sa.Column("dimension", sa.String(20), nullable=False, server_default="", index=True),
        sa.Column("outcome", sa.String(40), nullable=False, server_default="", index=True),
        sa.Column("explanation", sa.Text, nullable=False, server_default=""),
        sa.Column("evidence", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("confidence", sa.Float, nullable=True),
        sa.Column("method", sa.String(60), nullable=False, server_default=""),
        sa.Column("provider", sa.String(60), nullable=False, server_default=""),
        sa.Column("review_status", sa.String(20), nullable=False, server_default="PENDING_REVIEW", index=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        *_TS,
    )
    op.create_table(
        "citation_mismatches",
        sa.Column("id", STR, primary_key=True),
        sa.Column("check_id", STR, sa.ForeignKey("citation_checks.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("item_id", STR, sa.ForeignKey("citation_check_items.id", ondelete="CASCADE"), nullable=True, index=True),
        sa.Column("version_number", sa.Integer, nullable=False, server_default="1"),
        sa.Column("dimension", sa.String(20), nullable=False, server_default="IDENTITY"),
        sa.Column("field", sa.String(100), nullable=False, server_default=""),
        sa.Column("supplied", sa.Text, nullable=False, server_default=""),
        sa.Column("retrieved", sa.Text, nullable=False, server_default=""),
        sa.Column("kind", sa.String(40), nullable=False, server_default="mismatch"),
        *_TS,
    )
    op.create_table(
        "citation_proposition_assessments",
        sa.Column("id", STR, primary_key=True),
        sa.Column("check_id", STR, sa.ForeignKey("citation_checks.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("item_id", STR, sa.ForeignKey("citation_check_items.id", ondelete="CASCADE"), nullable=True, index=True),
        sa.Column("version_number", sa.Integer, nullable=False, server_default="1"),
        sa.Column("assessment", sa.String(40), nullable=False, server_default="", index=True),
        sa.Column("reasoning", sa.Text, nullable=False, server_default=""),
        sa.Column("supporting_passages", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("contradicting_passages", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("qualifications", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("origin_label", sa.String(40), nullable=False, server_default=""),
        sa.Column("confidence", sa.Float, nullable=True),
        sa.Column("method", sa.String(60), nullable=False, server_default=""),
        *_TS,
    )
    op.create_table(
        "citation_review_decisions",
        sa.Column("id", STR, primary_key=True),
        sa.Column("check_id", STR, sa.ForeignKey("citation_checks.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("item_id", STR, sa.ForeignKey("citation_check_items.id", ondelete="CASCADE"), nullable=True, index=True),
        sa.Column("action", sa.String(20), nullable=False, server_default="", index=True),
        sa.Column("dimension", sa.String(20), nullable=True),
        sa.Column("note", sa.Text, nullable=False, server_default=""),
        sa.Column("corrected_citation", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("reviewer_id", STR, sa.ForeignKey("users.id"), nullable=True),
        *_TS,
    )
    op.create_table(
        "citation_check_versions",
        sa.Column("id", STR, primary_key=True),
        sa.Column("check_id", STR, sa.ForeignKey("citation_checks.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("version_number", sa.Integer, nullable=False, server_default="1", index=True),
        sa.Column("overall_status", sa.String(30), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("results_snapshot", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("trigger", sa.String(40), nullable=False, server_default="create"),
        sa.Column("created_by", STR, sa.ForeignKey("users.id"), nullable=True),
        *_TS,
    )


def downgrade():
    for t in ("citation_check_versions", "citation_review_decisions",
              "citation_proposition_assessments", "citation_mismatches",
              "citation_dimension_results", "citation_check_items",
              "citation_checks"):
        op.drop_table(t)
