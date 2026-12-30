"""phase9: courtroom arena (simulations, runs, messages, findings, reports)"""
revision = "0010"
down_revision = "0009"
from alembic import op
import sqlalchemy as sa

STR = sa.String(36)
_TS = [sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
       sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False)]


def upgrade():
    op.create_table(
        "arena_simulations",
        sa.Column("id", STR, primary_key=True),
        sa.Column("organization_id", STR, nullable=False, index=True),
        sa.Column("case_id", STR, sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", STR, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sim_type", sa.String(30), nullable=False, server_default="full_case", index=True),
        sa.Column("title", sa.String(300), nullable=False, server_default=""),
        sa.Column("status", sa.String(20), nullable=False, server_default="DRAFT", index=True),
        sa.Column("config", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("issues", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("progress", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("error_message", sa.Text, nullable=False, server_default=""),
        sa.Column("context_version", sa.Integer, nullable=False, server_default="0"),
        sa.Column("cancelled_by", STR, sa.ForeignKey("users.id"), nullable=True),
        *_TS,
    )
    op.create_table(
        "arena_context_snapshots",
        sa.Column("id", STR, primary_key=True),
        sa.Column("simulation_id", STR, sa.ForeignKey("arena_simulations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("version_number", sa.Integer, nullable=False, server_default="1", index=True),
        sa.Column("package", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("warnings", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("created_by", STR, sa.ForeignKey("users.id"), nullable=True),
        *_TS,
    )
    op.create_table(
        "arena_agent_runs",
        sa.Column("id", STR, primary_key=True),
        sa.Column("simulation_id", STR, sa.ForeignKey("arena_simulations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("role", sa.String(30), nullable=False, server_default="", index=True),
        sa.Column("round_number", sa.Integer, nullable=False, server_default="1", index=True),
        sa.Column("turn_kind", sa.String(30), nullable=False, server_default="opening"),
        sa.Column("status", sa.String(20), nullable=False, server_default="QUEUED", index=True),
        sa.Column("output", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("error_message", sa.Text, nullable=False, server_default=""),
        sa.Column("elapsed_ms", sa.Integer, nullable=True),
        sa.Column("engine", sa.String(60), nullable=False, server_default="deterministic_v1"),
        sa.Column("context_version", sa.Integer, nullable=False, server_default="1"),
        *_TS,
    )
    op.create_table(
        "arena_messages",
        sa.Column("id", STR, primary_key=True),
        sa.Column("simulation_id", STR, sa.ForeignKey("arena_simulations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("role", sa.String(30), nullable=False, server_default="", index=True),
        sa.Column("turn_number", sa.Integer, nullable=False, server_default="0", index=True),
        sa.Column("text", sa.Text, nullable=False, server_default=""),
        sa.Column("sources", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("agent_run_id", STR, sa.ForeignKey("arena_agent_runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("user_id", STR, sa.ForeignKey("users.id"), nullable=True),
        *_TS,
    )
    op.create_table(
        "arena_findings",
        sa.Column("id", STR, primary_key=True),
        sa.Column("simulation_id", STR, sa.ForeignKey("arena_simulations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("agent_role", sa.String(30), nullable=False, server_default="", index=True),
        sa.Column("category", sa.String(40), nullable=False, server_default="", index=True),
        sa.Column("title", sa.String(300), nullable=False, server_default=""),
        sa.Column("detail", sa.Text, nullable=False, server_default=""),
        sa.Column("claim_ids", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("evidence_refs", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("authority_refs", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("hypothetical", sa.Boolean, nullable=False, server_default="false", index=True),
        sa.Column("verification_status", sa.String(30), nullable=False, server_default="UNVERIFIED"),
        sa.Column("agent_run_id", STR, sa.ForeignKey("arena_agent_runs.id", ondelete="SET NULL"), nullable=True),
        *_TS,
    )
    op.create_table(
        "arena_source_refs",
        sa.Column("id", STR, primary_key=True),
        sa.Column("simulation_id", STR, sa.ForeignKey("arena_simulations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("agent_run_id", STR, sa.ForeignKey("arena_agent_runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("kind", sa.String(30), nullable=False, server_default="", index=True),
        sa.Column("ref_id", sa.String(36), nullable=False, server_default="", index=True),
        sa.Column("label", sa.String(500), nullable=False, server_default=""),
        sa.Column("locator", sa.String(200), nullable=False, server_default=""),
        sa.Column("available", sa.Boolean, nullable=False, server_default="true"),
        *_TS,
    )
    op.create_table(
        "arena_reports",
        sa.Column("id", STR, primary_key=True),
        sa.Column("simulation_id", STR, sa.ForeignKey("arena_simulations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("version_number", sa.Integer, nullable=False, server_default="1", index=True),
        sa.Column("sections", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("generated_by", STR, sa.ForeignKey("users.id"), nullable=True),
        *_TS,
    )


def downgrade():
    for t in ("arena_reports", "arena_source_refs", "arena_findings",
              "arena_messages", "arena_agent_runs", "arena_context_snapshots",
              "arena_simulations"):
        op.drop_table(t)
