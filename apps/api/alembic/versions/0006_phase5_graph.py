"""phase5: versioned master case graph (nodes, edges, review overrides)"""
revision = "0006"
down_revision = "0005"
from alembic import op
import sqlalchemy as sa

STR = sa.String(36)


def upgrade():
    op.create_table(
        "graph_versions",
        sa.Column("id", STR, primary_key=True),
        sa.Column("organization_id", STR, nullable=False, index=True),
        sa.Column("case_id", STR, sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("version_number", sa.Integer, nullable=False, server_default="1", index=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="GENERATING", index=True),
        sa.Column("run_ids", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("document_ids", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("node_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("edge_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("stats", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("error_message", sa.Text, nullable=False, server_default=""),
        sa.Column("created_by", STR, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "graph_nodes",
        sa.Column("id", STR, primary_key=True),
        sa.Column("version_id", STR, sa.ForeignKey("graph_versions.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("organization_id", STR, nullable=False, index=True),
        sa.Column("case_id", STR, nullable=False, index=True),
        sa.Column("node_type", sa.String(30), nullable=False, index=True),
        sa.Column("node_key", sa.String(500), nullable=False, index=True),
        sa.Column("label", sa.String(500), nullable=False, server_default=""),
        sa.Column("source_kind", sa.String(40), nullable=False, server_default=""),
        sa.Column("source_id", sa.String(36), nullable=False, server_default=""),
        sa.Column("document_id", STR, sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=True, index=True),
        sa.Column("page_number", sa.Integer, nullable=True),
        sa.Column("quote_text", sa.Text, nullable=False, server_default=""),
        sa.Column("extraction_run_id", sa.String(36), nullable=False, server_default="", index=True),
        sa.Column("origin", sa.String(20), nullable=False, server_default="EXPLICIT", index=True),
        sa.Column("confidence", sa.Float, nullable=False, server_default="0.5"),
        sa.Column("review_status", sa.String(25), nullable=False, server_default="PENDING_REVIEW", index=True),
        sa.Column("reviewed_by", STR, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewer_note", sa.Text, nullable=False, server_default=""),
        sa.Column("epistemic", sa.String(30), nullable=False, server_default=""),
        sa.Column("meta", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_nodes_case_version", "graph_nodes", ["case_id", "version_id"])
    op.create_index("ix_nodes_version_type", "graph_nodes", ["version_id", "node_type"])
    op.create_table(
        "graph_edges",
        sa.Column("id", STR, primary_key=True),
        sa.Column("version_id", STR, sa.ForeignKey("graph_versions.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("organization_id", STR, nullable=False, index=True),
        sa.Column("case_id", STR, nullable=False, index=True),
        sa.Column("edge_type", sa.String(30), nullable=False, index=True),
        sa.Column("edge_key", sa.String(700), nullable=False, index=True),
        sa.Column("source_node_id", STR, sa.ForeignKey("graph_nodes.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("target_node_id", STR, sa.ForeignKey("graph_nodes.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("origin", sa.String(20), nullable=False, server_default="EXPLICIT", index=True),
        sa.Column("confidence", sa.Float, nullable=False, server_default="0.5"),
        sa.Column("review_status", sa.String(25), nullable=False, server_default="PENDING_REVIEW", index=True),
        sa.Column("reviewed_by", STR, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewer_note", sa.Text, nullable=False, server_default=""),
        sa.Column("document_id", STR, sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=True, index=True),
        sa.Column("page_number", sa.Integer, nullable=True),
        sa.Column("quote_text", sa.Text, nullable=False, server_default=""),
        sa.Column("provenance", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_edges_case_version", "graph_edges", ["case_id", "version_id"])
    op.create_index("ix_edges_version_type", "graph_edges", ["version_id", "edge_type"])
    op.create_index("ix_edges_endpoints", "graph_edges", ["source_node_id", "target_node_id"])
    op.create_table(
        "graph_review_overrides",
        sa.Column("id", STR, primary_key=True),
        sa.Column("organization_id", STR, nullable=False, index=True),
        sa.Column("case_id", STR, nullable=False, index=True),
        sa.Column("target_kind", sa.String(10), nullable=False, index=True),
        sa.Column("target_key", sa.String(700), nullable=False, index=True),
        sa.Column("review_status", sa.String(25), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("corrected_label", sa.Text, nullable=False, server_default=""),
        sa.Column("reviewer_note", sa.Text, nullable=False, server_default=""),
        sa.Column("reviewed_by", STR, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("case_id", "target_kind", "target_key", name="uq_graph_override"),
    )


def downgrade():
    op.drop_table("graph_review_overrides")
    op.drop_index("ix_edges_endpoints", table_name="graph_edges")
    op.drop_index("ix_edges_version_type", table_name="graph_edges")
    op.drop_index("ix_edges_case_version", table_name="graph_edges")
    op.drop_table("graph_edges")
    op.drop_index("ix_nodes_version_type", table_name="graph_nodes")
    op.drop_index("ix_nodes_case_version", table_name="graph_nodes")
    op.drop_table("graph_nodes")
    op.drop_table("graph_versions")
