"""Phase 2 documents, pages, processing jobs"""
revision = "0003"
down_revision = "0002"
import sqlalchemy as sa

from alembic import op


def upgrade():
    op.create_table("documents", sa.Column("id", sa.String(36), primary_key=True), sa.Column("case_id", sa.String(36), sa.ForeignKey("cases.id", ondelete="CASCADE"), index=True), sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), index=True), sa.Column("uploaded_by", sa.String(36), sa.ForeignKey("users.id"), index=True), sa.Column("original_filename", sa.String(300)), sa.Column("stored_filename", sa.String(300)), sa.Column("storage_key", sa.String(500), unique=True), sa.Column("storage_backend", sa.String(20)), sa.Column("mime_type", sa.String(100)), sa.Column("file_extension", sa.String(10)), sa.Column("file_size", sa.Integer()), sa.Column("sha256_checksum", sa.String(64), index=True), sa.Column("document_category", sa.String(100)), sa.Column("page_count", sa.Integer()), sa.Column("processing_status", sa.String(25), index=True), sa.Column("processing_error", sa.Text()), sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True), sa.Column("created_at", sa.DateTime(timezone=True)), sa.Column("updated_at", sa.DateTime(timezone=True)))
    op.create_table("document_pages", sa.Column("id", sa.String(36), primary_key=True), sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id", ondelete="CASCADE"), index=True), sa.Column("page_number", sa.Integer()), sa.Column("extracted_text", sa.Text()), sa.Column("extraction_method", sa.String(30)), sa.Column("ocr_confidence", sa.Float(), nullable=True), sa.Column("processing_status", sa.String(20)), sa.Column("error_message", sa.Text()), sa.Column("created_at", sa.DateTime(timezone=True)), sa.Column("updated_at", sa.DateTime(timezone=True)), sa.UniqueConstraint("document_id", "page_number", name="uq_doc_page"))
    op.create_table("processing_jobs", sa.Column("id", sa.String(36), primary_key=True), sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id", ondelete="CASCADE"), index=True), sa.Column("task_id", sa.String(100), index=True), sa.Column("job_type", sa.String(50)), sa.Column("status", sa.String(20), index=True), sa.Column("retry_count", sa.Integer()), sa.Column("started_at", sa.DateTime(timezone=True), nullable=True), sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True), sa.Column("error_message", sa.Text()), sa.Column("created_at", sa.DateTime(timezone=True)), sa.Column("updated_at", sa.DateTime(timezone=True)))

def downgrade():
    for t in ("processing_jobs", "document_pages", "documents"): op.drop_table(t)
