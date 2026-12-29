"""phase4: RAG chunks, embeddings, conversations, index state"""
revision = "0005"
down_revision = "0004"
from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import TSVECTOR

STR = sa.String(36)


def upgrade():
    op.create_table(
        "document_chunks",
        sa.Column("id", STR, primary_key=True),
        sa.Column("organization_id", STR, nullable=False, index=True),
        sa.Column("case_id", STR, nullable=False, index=True),
        sa.Column("document_id", STR, sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("page_number", sa.Integer, nullable=False),
        sa.Column("page_ref_id", STR, nullable=False, server_default=""),
        sa.Column("chunk_index", sa.Integer, nullable=False),
        sa.Column("char_start", sa.Integer, nullable=False, server_default="0"),
        sa.Column("char_end", sa.Integer, nullable=False, server_default="0"),
        sa.Column("heading", sa.String(500), nullable=False, server_default=""),
        sa.Column("chunk_text", sa.Text, nullable=False, server_default=""),
        sa.Column("extraction_method", sa.String(40), nullable=False, server_default=""),
        sa.Column("index_version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("tsv", TSVECTOR, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("document_id", "chunk_index", name="uq_chunk_doc_idx"),
    )
    op.create_index("ix_chunks_case_doc", "document_chunks", ["case_id", "document_id"])
    op.create_index("ix_chunks_tsv", "document_chunks", ["tsv"], postgresql_using="gin")
    op.create_table(
        "chunk_embeddings",
        sa.Column("id", STR, primary_key=True),
        sa.Column("chunk_id", STR, sa.ForeignKey("document_chunks.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("model", sa.String(100), nullable=False, index=True),
        sa.Column("dim", sa.Integer, nullable=False),
        sa.Column("embedding", Vector, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("chunk_id", "model", "dim", name="uq_embedding_chunk_model"),
    )
    op.create_table(
        "case_conversations",
        sa.Column("id", STR, primary_key=True),
        sa.Column("organization_id", STR, nullable=False, index=True),
        sa.Column("case_id", STR, sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", STR, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("title", sa.String(300), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "conversation_messages",
        sa.Column("id", STR, primary_key=True),
        sa.Column("conversation_id", STR, sa.ForeignKey("case_conversations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("content", sa.Text, nullable=False, server_default=""),
        sa.Column("answer", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("sources", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("model", sa.String(100), nullable=False, server_default=""),
        sa.Column("index_version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "answer_citations",
        sa.Column("id", STR, primary_key=True),
        sa.Column("message_id", STR, sa.ForeignKey("conversation_messages.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("chunk_id", STR, nullable=False, server_default=""),
        sa.Column("document_id", STR, nullable=False, server_default=""),
        sa.Column("document_name", STR, nullable=False, server_default=""),
        sa.Column("page_number", sa.Integer, nullable=True),
        sa.Column("quote_text", sa.Text, nullable=False, server_default=""),
        sa.Column("retrieval_method", sa.String(60), nullable=False, server_default=""),
        sa.Column("supports_points", sa.JSON, nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "case_index_state",
        sa.Column("case_id", STR, sa.ForeignKey("cases.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("stats", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    for t in ("case_index_state", "answer_citations", "conversation_messages",
              "case_conversations", "chunk_embeddings"):
        op.drop_table(t)
    op.drop_index("ix_chunks_tsv", table_name="document_chunks")
    op.drop_index("ix_chunks_case_doc", table_name="document_chunks")
    op.drop_table("document_chunks")
