"""phase6: versioned evidence mapping + case timeline (links, entries, conflicts, overrides)"""
revision = "0007"
down_revision = "0006"
from alembic import op
import sqlalchemy as sa

STR = sa.String(36)

_TS = [sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
       sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False)]


def _version_cols():
    return [
        sa.Column("organization_id", STR, nullable=False, index=True),
        sa.Column("case_id", STR, sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("version_number", sa.Integer, nullable=False, server_default="1", index=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="GENERATING", index=True),
        sa.Column("run_ids", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("document_ids", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("stats", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("error_message", sa.Text, nullable=False, server_default=""),
        sa.Column("created_by", STR, sa.ForeignKey("users.id"), nullable=True),
    ]


def _review_cols():
    return [
        sa.Column("review_status", sa.String(25), nullable=False, server_default="PENDING_REVIEW", index=True),
        sa.Column("reviewed_by", STR, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewer_note", sa.Text, nullable=False, server_default=""),
    ]


def upgrade():
    op.create_table(
        "evidence_map_versions",
        sa.Column("id", STR, primary_key=True),
        *_version_cols(),
        sa.Column("claim_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("link_count", sa.Integer, nullable=False, server_default="0"),
        *_TS,
    )
    op.create_table(
        "evidence_links",
        sa.Column("id", STR, primary_key=True),
        sa.Column("version_id", STR, sa.ForeignKey("evidence_map_versions.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("organization_id", STR, nullable=False, index=True),
        sa.Column("case_id", STR, nullable=False, index=True),
        sa.Column("link_key", sa.String(700), nullable=False, index=True),
        sa.Column("claim_id", sa.String(36), nullable=False, index=True),
        sa.Column("evidence_ref_id", sa.String(36), nullable=False, index=True),
        sa.Column("relationship_type", sa.String(30), nullable=False, index=True),
        sa.Column("direction", sa.String(30), nullable=False, server_default="EVIDENCE_TO_CLAIM"),
        sa.Column("origin", sa.String(20), nullable=False, server_default="AI_SUGGESTED", index=True),
        sa.Column("confidence", sa.Float, nullable=False, server_default="0.5"),
        *_review_cols(),
        sa.Column("document_id", STR, sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=True, index=True),
        sa.Column("page_number", sa.Integer, nullable=True),
        sa.Column("quote_text", sa.Text, nullable=False, server_default=""),
        sa.Column("provenance", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("claim_node_key", sa.String(500), nullable=False, server_default=""),
        sa.Column("evidence_node_key", sa.String(500), nullable=False, server_default=""),
        *_TS,
    )
    op.create_index("ix_links_case_version", "evidence_links", ["case_id", "version_id"])
    op.create_index("ix_links_version_claim", "evidence_links", ["version_id", "claim_id"])
    op.create_index("ix_links_version_evidence", "evidence_links", ["version_id", "evidence_ref_id"])
    op.create_table(
        "evidence_link_overrides",
        sa.Column("id", STR, primary_key=True),
        sa.Column("organization_id", STR, nullable=False, index=True),
        sa.Column("case_id", STR, nullable=False, index=True),
        sa.Column("link_key", sa.String(700), nullable=False, index=True),
        sa.Column("review_status", sa.String(25), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("relationship_type", sa.String(30), nullable=False, server_default=""),
        sa.Column("reviewer_note", sa.Text, nullable=False, server_default=""),
        sa.Column("reviewed_by", STR, sa.ForeignKey("users.id"), nullable=True),
        *_TS,
        sa.UniqueConstraint("case_id", "link_key", name="uq_evidence_override"),
    )
    op.create_table(
        "evidence_manual_links",
        sa.Column("id", STR, primary_key=True),
        sa.Column("organization_id", STR, nullable=False, index=True),
        sa.Column("case_id", STR, nullable=False, index=True),
        sa.Column("claim_id", sa.String(36), nullable=False, index=True),
        sa.Column("evidence_ref_id", sa.String(36), nullable=False, index=True),
        sa.Column("relationship_type", sa.String(30), nullable=False, server_default="SUPPORTS", index=True),
        sa.Column("reviewer_note", sa.Text, nullable=False, server_default=""),
        sa.Column("provenance", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("status", sa.String(20), nullable=False, server_default="ACTIVE", index=True),
        sa.Column("created_by", STR, sa.ForeignKey("users.id"), nullable=True),
        *_TS,
        sa.UniqueConstraint("case_id", "claim_id", "evidence_ref_id", name="uq_evidence_manual"),
    )
    op.create_table(
        "timeline_versions",
        sa.Column("id", STR, primary_key=True),
        *_version_cols(),
        sa.Column("event_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("conflict_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("undated_count", sa.Integer, nullable=False, server_default="0"),
        *_TS,
    )
    op.create_table(
        "timeline_entries",
        sa.Column("id", STR, primary_key=True),
        sa.Column("version_id", STR, sa.ForeignKey("timeline_versions.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("organization_id", STR, nullable=False, index=True),
        sa.Column("case_id", STR, nullable=False, index=True),
        sa.Column("entry_key", sa.String(500), nullable=False, index=True),
        sa.Column("event_id", sa.String(36), nullable=False, index=True),
        sa.Column("description", sa.Text, nullable=False, server_default=""),
        sa.Column("event_category", sa.String(40), nullable=False, server_default="other", index=True),
        sa.Column("date_as_written", sa.String(200), nullable=False, server_default=""),
        sa.Column("normalized_date", sa.String(20), nullable=True),
        sa.Column("date_precision", sa.String(20), nullable=False, server_default="unknown", index=True),
        sa.Column("date_status", sa.String(20), nullable=False, server_default="UNDATED", index=True),
        sa.Column("sort_key", sa.String(30), nullable=False, server_default="~~~~", index=True),
        sa.Column("document_date", sa.String(30), nullable=True),
        sa.Column("document_id", STR, sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=True, index=True),
        sa.Column("page_number", sa.Integer, nullable=True),
        sa.Column("quote_text", sa.Text, nullable=False, server_default=""),
        sa.Column("extraction_run_id", sa.String(36), nullable=False, server_default="", index=True),
        sa.Column("entities", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("related_claim_ids", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("related_evidence_ids", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("origin", sa.String(20), nullable=False, server_default="EXPLICIT", index=True),
        sa.Column("confidence", sa.Float, nullable=False, server_default="0.5"),
        *_review_cols(),
        sa.Column("conflict_group_id", sa.String(36), nullable=True, index=True),
        sa.Column("graph_node_key", sa.String(500), nullable=False, server_default=""),
        sa.Column("provenance", sa.JSON, nullable=False, server_default="{}"),
        *_TS,
    )
    op.create_index("ix_entries_case_version", "timeline_entries", ["case_id", "version_id"])
    op.create_index("ix_entries_version_sort", "timeline_entries", ["version_id", "sort_key"])
    op.create_table(
        "timeline_conflicts",
        sa.Column("id", STR, primary_key=True),
        sa.Column("version_id", STR, sa.ForeignKey("timeline_versions.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("organization_id", STR, nullable=False, index=True),
        sa.Column("case_id", STR, nullable=False, index=True),
        sa.Column("conflict_group_id", sa.String(36), nullable=False, index=True),
        sa.Column("entry_ids", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("reason", sa.Text, nullable=False, server_default=""),
        sa.Column("statements", sa.JSON, nullable=False, server_default="[]"),
        *_review_cols(),
        *_TS,
    )
    op.create_table(
        "timeline_entry_overrides",
        sa.Column("id", STR, primary_key=True),
        sa.Column("organization_id", STR, nullable=False, index=True),
        sa.Column("case_id", STR, nullable=False, index=True),
        sa.Column("entry_key", sa.String(500), nullable=False, index=True),
        sa.Column("review_status", sa.String(25), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("corrected_date_as_written", sa.String(200), nullable=False, server_default=""),
        sa.Column("corrected_normalized_date", sa.String(20), nullable=True),
        sa.Column("corrected_precision", sa.String(20), nullable=False, server_default=""),
        sa.Column("reviewer_note", sa.Text, nullable=False, server_default=""),
        sa.Column("reviewed_by", STR, sa.ForeignKey("users.id"), nullable=True),
        *_TS,
        sa.UniqueConstraint("case_id", "entry_key", name="uq_timeline_override"),
    )


def downgrade():
    op.drop_table("timeline_entry_overrides")
    op.drop_table("timeline_conflicts")
    op.drop_index("ix_entries_version_sort", table_name="timeline_entries")
    op.drop_index("ix_entries_case_version", table_name="timeline_entries")
    op.drop_table("timeline_entries")
    op.drop_table("timeline_versions")
    op.drop_table("evidence_manual_links")
    op.drop_table("evidence_link_overrides")
    op.drop_index("ix_links_version_evidence", table_name="evidence_links")
    op.drop_index("ix_links_version_claim", table_name="evidence_links")
    op.drop_index("ix_links_case_version", table_name="evidence_links")
    op.drop_table("evidence_links")
    op.drop_table("evidence_map_versions")
