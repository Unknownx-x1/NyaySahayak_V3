import uuid
from datetime import UTC, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from app.db.session import Base


class TSVector(TypeDecorator):
    """PostgreSQL TSVECTOR for full-text search; plain TEXT on other backends
    (SQLite in tests) so metadata.create_all stays portable. The GIN index and
    tsvector population live in the migration / PG-only code paths."""
    impl = Text
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(postgresql.TSVECTOR())
        return dialect.type_descriptor(Text())


def uid() -> str: return str(uuid.uuid4())
def now() -> datetime: return datetime.now(UTC)

class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

class User(TimestampMixin, Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    hashed_password: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    memberships = relationship("OrganizationMember", back_populates="user", cascade="all, delete-orphan")

class Organization(TimestampMixin, Base):
    __tablename__ = "organizations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(200), index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    members = relationship("OrganizationMember", back_populates="organization", cascade="all, delete-orphan")
    cases = relationship("Case", back_populates="organization", cascade="all, delete-orphan")

class OrganizationMember(TimestampMixin, Base):
    __tablename__ = "organization_members"
    __table_args__ = (UniqueConstraint("organization_id", "user_id", name="uq_org_user"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20), default="member")  # owner|admin|member|viewer
    user = relationship("User", back_populates="memberships")
    organization = relationship("Organization", back_populates="members")

class Session(TimestampMixin, Base):
    __tablename__ = "sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    refresh_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    user_agent: Mapped[str] = mapped_column(String(300), default="")

class PasswordReset(TimestampMixin, Base):
    __tablename__ = "password_resets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

class Case(TimestampMixin, Base):
    __tablename__ = "cases"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(300), index=True)
    case_number: Mapped[str] = mapped_column(String(100), default="", index=True)
    case_type: Mapped[str] = mapped_column(String(50), default="civil", index=True)  # civil|criminal|writ|arbitration|other
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)  # active|archived
    jurisdiction: Mapped[str] = mapped_column(String(200), default="")
    court: Mapped[str] = mapped_column(String(200), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    organization = relationship("Organization", back_populates="cases")
    parties = relationship("CaseParty", back_populates="case", cascade="all, delete-orphan")
    permissions = relationship("CasePermission", back_populates="case", cascade="all, delete-orphan")

class CaseParty(TimestampMixin, Base):
    __tablename__ = "case_parties"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    party_type: Mapped[str] = mapped_column(String(30), default="petitioner")  # petitioner|respondent|intervenor|other
    contact: Mapped[str] = mapped_column(String(200), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    case = relationship("Case", back_populates="parties")

class CasePermission(TimestampMixin, Base):
    __tablename__ = "case_permissions"
    __table_args__ = (UniqueConstraint("case_id", "user_id", name="uq_case_user"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    level: Mapped[str] = mapped_column(String(20), default="view")  # view|edit|admin
    granted_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    case = relationship("Case", back_populates="permissions")

class Document(TimestampMixin, Base):
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    uploaded_by: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    original_filename: Mapped[str] = mapped_column(String(300))
    stored_filename: Mapped[str] = mapped_column(String(300))
    storage_key: Mapped[str] = mapped_column(String(500), unique=True)
    storage_backend: Mapped[str] = mapped_column(String(20), default="s3")
    mime_type: Mapped[str] = mapped_column(String(100))
    file_extension: Mapped[str] = mapped_column(String(10))
    file_size: Mapped[int] = mapped_column(Integer)
    sha256_checksum: Mapped[str] = mapped_column(String(64), index=True)
    document_category: Mapped[str] = mapped_column(String(100), default="")
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    processing_status: Mapped[str] = mapped_column(String(25), default="UPLOADED", index=True)  # UPLOADED|QUEUED|PROCESSING|COMPLETED|PARTIALLY_COMPLETED|FAILED
    processing_error: Mapped[str] = mapped_column(Text, default="")
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pages = relationship("DocumentPage", back_populates="document", cascade="all, delete-orphan", order_by="DocumentPage.page_number")
    jobs = relationship("ProcessingJob", back_populates="document", cascade="all, delete-orphan")
    chunks = relationship("DocumentChunk", back_populates="document", cascade="all, delete-orphan")

class DocumentPage(TimestampMixin, Base):
    __tablename__ = "document_pages"
    __table_args__ = (UniqueConstraint("document_id", "page_number", name="uq_doc_page"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    page_number: Mapped[int] = mapped_column(Integer)  # starts at 1; logical page for docx/txt
    extracted_text: Mapped[str] = mapped_column(Text, default="")
    extraction_method: Mapped[str] = mapped_column(String(30), default="none")  # pdf_text|ocr_tesseract|ocr_easyocr|docx|txt|none
    ocr_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    processing_status: Mapped[str] = mapped_column(String(20), default="PENDING")  # COMPLETED|FAILED|EMPTY
    error_message: Mapped[str] = mapped_column(Text, default="")
    document = relationship("Document", back_populates="pages")

class ProcessingJob(TimestampMixin, Base):
    __tablename__ = "processing_jobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    task_id: Mapped[str] = mapped_column(String(100), default="", index=True)
    job_type: Mapped[str] = mapped_column(String(50), default="extract_text")
    status: Mapped[str] = mapped_column(String(20), default="QUEUED", index=True)  # QUEUED|RUNNING|COMPLETED|PARTIALLY_COMPLETED|FAILED
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[str] = mapped_column(Text, default="")
    document = relationship("Document", back_populates="jobs")

class IntelMixin(TimestampMixin):
    """Shared provenance + review columns. Items snapshot page_number/quote_text (no page FK)
    so Phase 2 page reprocessing can never silently delete intelligence."""
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str] = mapped_column(String(36), index=True)
    # NOTE: each table declares its own document_id FK to documents.id (CASCADE).
    extraction_run_id: Mapped[str] = mapped_column(String(36), index=True)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quote_text: Mapped[str] = mapped_column(Text, default="")
    extraction_method: Mapped[str] = mapped_column(String(40), default="rules_v1")
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    review_status: Mapped[str] = mapped_column(String(25), default="PENDING_REVIEW", index=True)  # PENDING_REVIEW|ACCEPTED|REJECTED|CORRECTED|NEEDS_CLARIFICATION
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewer_note: Mapped[str] = mapped_column(Text, default="")
    corrected_field: Mapped[str] = mapped_column(String(50), default="")
    corrected_text: Mapped[str] = mapped_column(Text, default="")

class ExtractionRun(TimestampMixin, Base):
    __tablename__ = "extraction_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str] = mapped_column(String(36), index=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    task_id: Mapped[str] = mapped_column(String(100), default="", index=True)
    requested_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    engine: Mapped[str] = mapped_column(String(60), default="rules_v1")  # rules_v1 | openai:<model> | gemini:<model> | ollama:<model>
    status: Mapped[str] = mapped_column(String(20), default="QUEUED", index=True)  # QUEUED|RUNNING|COMPLETED|PARTIAL|FAILED
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    error_message: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

class DocumentClassification(IntelMixin, Base):
    __tablename__ = "document_classifications"
    __table_args__ = (UniqueConstraint("extraction_run_id", "document_id", name="uq_class_run_doc"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    predicted_type: Mapped[str] = mapped_column(String(50), default="other")
    user_category: Mapped[str] = mapped_column(String(100), default="")
    rationale: Mapped[str] = mapped_column(Text, default="")

class ExtractedEntity(IntelMixin, Base):
    __tablename__ = "extracted_entities"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    name_as_written: Mapped[str] = mapped_column(String(300))
    normalized_name: Mapped[str] = mapped_column(String(300), index=True)
    category: Mapped[str] = mapped_column(String(40), default="other")  # individual|company|organization|government_department|court|tribunal|advocate|judge|witness|government_official|other
    roles: Mapped[list] = mapped_column(JSON, default=list)
    aliases: Mapped[list] = mapped_column(JSON, default=list)

class EntityMention(TimestampMixin, Base):
    __tablename__ = "entity_mentions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    entity_id: Mapped[str] = mapped_column(ForeignKey("extracted_entities.id", ondelete="CASCADE"), index=True)
    extraction_run_id: Mapped[str] = mapped_column(String(36), index=True)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quote_text: Mapped[str] = mapped_column(Text, default="")
    char_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    char_end: Mapped[int | None] = mapped_column(Integer, nullable=True)

class ExtractedFact(IntelMixin, Base):
    __tablename__ = "extracted_facts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    statement_text: Mapped[str] = mapped_column(Text, default="")
    normalized_text: Mapped[str] = mapped_column(Text, default="")
    fact_category: Mapped[str] = mapped_column(String(40), default="other")
    epistemic: Mapped[str] = mapped_column(String(30), default="UNKNOWN", index=True)  # ALLEGATION|ADMISSION|DENIAL|DOCUMENTARY_STATEMENT|DISPUTED|AI_INFERENCE|UNKNOWN
    attributed_to: Mapped[str] = mapped_column(String(300), default="")
    entities: Mapped[list] = mapped_column(JSON, default=list)

class ExtractedClaim(IntelMixin, Base):
    __tablename__ = "extracted_claims"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    claimant: Mapped[str] = mapped_column(String(300), default="")
    opposing_party: Mapped[str] = mapped_column(String(300), default="")
    claim_kind: Mapped[str] = mapped_column(String(30), default="main")  # main|counterclaim|defence|procedural|relief|alternative
    relief_requested: Mapped[str] = mapped_column(Text, default="")
    supporting_quotes: Mapped[list] = mapped_column(JSON, default=list)

class ExtractedEvent(IntelMixin, Base):
    __tablename__ = "extracted_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    event_category: Mapped[str] = mapped_column(String(40), default="other")
    date_as_written: Mapped[str] = mapped_column(String(200), default="")
    normalized_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    date_precision: Mapped[str] = mapped_column(String(20), default="unknown")  # exact|month|year|range|relative|unknown
    entities: Mapped[list] = mapped_column(JSON, default=list)

class LegalReference(IntelMixin, Base):
    __tablename__ = "legal_references"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    act_name: Mapped[str] = mapped_column(String(300), default="")
    provision: Mapped[str] = mapped_column(String(200), default="")
    subsection: Mapped[str] = mapped_column(String(200), default="")
    article_rule: Mapped[str] = mapped_column(String(200), default="")
    court_name: Mapped[str] = mapped_column(String(300), default="")
    case_name: Mapped[str] = mapped_column(String(300), default="")
    citation_string: Mapped[str] = mapped_column(String(300), default="")
    exact_text: Mapped[str] = mapped_column(Text, default="")

class EvidenceReference(IntelMixin, Base):
    __tablename__ = "evidence_references"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    evidence_type: Mapped[str] = mapped_column(String(50), default="other")
    exhibit_ref: Mapped[str] = mapped_column(String(100), default="")
    related_party: Mapped[str] = mapped_column(String(300), default="")
    evidence_presence: Mapped[str] = mapped_column(String(20), default="unclear")  # mentioned|attached|contained|unclear

class FinancialRecord(IntelMixin, Base):
    __tablename__ = "financial_records"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    amount_text: Mapped[str] = mapped_column(String(300), default="")
    currency: Mapped[str] = mapped_column(String(10), default="INR")
    amount_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    fin_category: Mapped[str] = mapped_column(String(40), default="other")
    payer: Mapped[str] = mapped_column(String(300), default="")
    payee: Mapped[str] = mapped_column(String(300), default="")
    date_text: Mapped[str] = mapped_column(String(200), default="")
    payment_status: Mapped[str] = mapped_column(String(20), default="unknown")  # paid|due|unknown (only when explicitly stated)

class ContradictionCandidate(IntelMixin, Base):
    __tablename__ = "contradiction_candidates"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    statement_a: Mapped[str] = mapped_column(Text, default="")
    document_a_id: Mapped[str] = mapped_column(String(36), default="")
    page_a: Mapped[int | None] = mapped_column(Integer, nullable=True)
    statement_b: Mapped[str] = mapped_column(Text, default="")
    document_b_id: Mapped[str] = mapped_column(String(36), default="")
    page_b: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="")

class DocumentChunk(TimestampMixin, Base):
    """Provenance-preserving retrieval unit. Snapshots page_number/page_ref_id (no page FK)
    so Phase 2 page reprocessing can never silently rewrite retrieval provenance."""
    __tablename__ = "document_chunks"
    __table_args__ = (UniqueConstraint("document_id", "chunk_index", name="uq_chunk_doc_idx"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str] = mapped_column(String(36), index=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    page_number: Mapped[int] = mapped_column(Integer)
    page_ref_id: Mapped[str] = mapped_column(String(36), default="")
    chunk_index: Mapped[int] = mapped_column(Integer)
    char_start: Mapped[int] = mapped_column(Integer, default=0)
    char_end: Mapped[int] = mapped_column(Integer, default=0)
    heading: Mapped[str] = mapped_column(String(500), default="")
    chunk_text: Mapped[str] = mapped_column(Text, default="")
    extraction_method: Mapped[str] = mapped_column(String(40), default="")
    index_version: Mapped[int] = mapped_column(Integer, default=1)
    # Full-text vector, populated on PostgreSQL only (None on SQLite/test backends).
    tsv: Mapped[str | None] = mapped_column(TSVector, nullable=True)
    document = relationship("Document", back_populates="chunks")
    embeddings = relationship("ChunkEmbedding", back_populates="chunk", cascade="all, delete-orphan")

class ChunkEmbedding(Base):
    """One embedding row per (chunk, model, dim). Vector has no fixed dimension so
    incompatible models can never mix: vector search always prefilters model+dim."""
    __tablename__ = "chunk_embeddings"
    __table_args__ = (UniqueConstraint("chunk_id", "model", "dim", name="uq_embedding_chunk_model"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    chunk_id: Mapped[str] = mapped_column(ForeignKey("document_chunks.id", ondelete="CASCADE"), index=True)
    model: Mapped[str] = mapped_column(String(100), index=True)  # e.g. openai:text-embedding-3-small
    dim: Mapped[int] = mapped_column(Integer)
    embedding: Mapped[list] = mapped_column(Vector)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    chunk = relationship("DocumentChunk", back_populates="embeddings")

class CaseConversation(TimestampMixin, Base):
    __tablename__ = "case_conversations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300), default="")
    messages = relationship("ConversationMessage", back_populates="conversation", cascade="all, delete-orphan")

class ConversationMessage(Base):
    __tablename__ = "conversation_messages"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("case_conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))  # user|assistant
    content: Mapped[str] = mapped_column(Text, default="")
    # assistant only: validated structured answer (answer/key_points/citations/limitations/...)
    answer: Mapped[dict] = mapped_column(JSON, default=dict)
    # retrieval trace: candidate chunk ids, per-method ranks, rerank scores (debugging, not legal confidence)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    model: Mapped[str] = mapped_column(String(100), default="")
    index_version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    conversation = relationship("CaseConversation", back_populates="messages")
    citations = relationship("AnswerCitation", back_populates="message", cascade="all, delete-orphan")

class AnswerCitation(Base):
    """Persisted citation snapshots (no chunk FK: chunks are rebuilt on reindex)."""
    __tablename__ = "answer_citations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    message_id: Mapped[str] = mapped_column(ForeignKey("conversation_messages.id", ondelete="CASCADE"), index=True)
    # Structured sources use intel:<kind>:<uuid> instead of a bare chunk UUID.
    chunk_id: Mapped[str] = mapped_column(String(128), default="")
    document_id: Mapped[str] = mapped_column(String(36), default="")
    document_name: Mapped[str] = mapped_column(String(300), default="")
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quote_text: Mapped[str] = mapped_column(Text, default="")
    retrieval_method: Mapped[str] = mapped_column(String(60), default="")
    supports_points: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    message = relationship("ConversationMessage", back_populates="citations")

class CaseIndexState(Base):
    __tablename__ = "case_index_state"
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


GRAPH_NODE_TYPES = ("PERSON", "ORGANIZATION", "FACT", "CLAIM", "EVENT", "DOCUMENT",
                    "EVIDENCE", "LEGAL_REFERENCE", "FINANCIAL_RECORD")
GRAPH_EDGE_TYPES = ("INVOLVES", "ALLEGES", "ADMITS", "DENIES", "CLAIMED_BY", "FILED_BY",
                    "MENTIONED_IN", "REFERS_TO", "PARTICIPATED_IN", "OCCURRED_ON",
                    "SUPPORTS", "RELATES_TO", "ATTACHED_TO", "CONTAINS", "CITES",
                    "CONTRADICTS_CANDIDATE", "POSSIBLE_MATCH")
GRAPH_ORIGINS = ("EXPLICIT", "AI_INFERRED")
GRAPH_REVIEW = ("PENDING_REVIEW", "ACCEPTED", "REJECTED", "CORRECTED", "NEEDS_CLARIFICATION")
GRAPH_VERSION_STATUS = ("CURRENT", "SUPERSEDED", "GENERATING", "FAILED", "STALE")


class GraphVersion(TimestampMixin, Base):
    """One versioned snapshot of a case's Master Case Graph. Only one CURRENT row
    per case; older successes become SUPERSEDED. FAILED rows are retained for audit
    and never replace the last good snapshot."""
    __tablename__ = "graph_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    version_number: Mapped[int] = mapped_column(Integer, default=1, index=True)
    status: Mapped[str] = mapped_column(String(20), default="GENERATING", index=True)
    run_ids: Mapped[list] = mapped_column(JSON, default=list)
    document_ids: Mapped[list] = mapped_column(JSON, default=list)
    node_count: Mapped[int] = mapped_column(Integer, default=0)
    edge_count: Mapped[int] = mapped_column(Integer, default=0)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    error_message: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    nodes = relationship("GraphNode", back_populates="version", cascade="all, delete-orphan")
    edges = relationship("GraphEdge", back_populates="version", cascade="all, delete-orphan")


class GraphNode(TimestampMixin, Base):
    """Snapshot node. node_key is stable across regenerations
    (node_type + source identity) so human review overrides survive rebuilds."""
    __tablename__ = "graph_nodes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    version_id: Mapped[str] = mapped_column(ForeignKey("graph_versions.id", ondelete="CASCADE"), index=True)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str] = mapped_column(String(36), index=True)
    node_type: Mapped[str] = mapped_column(String(30), index=True)
    node_key: Mapped[str] = mapped_column(String(500), index=True)
    label: Mapped[str] = mapped_column(String(500), default="")
    source_kind: Mapped[str] = mapped_column(String(40), default="")
    source_id: Mapped[str] = mapped_column(String(36), default="")
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), nullable=True, index=True)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quote_text: Mapped[str] = mapped_column(Text, default="")
    extraction_run_id: Mapped[str] = mapped_column(String(36), default="", index=True)
    origin: Mapped[str] = mapped_column(String(20), default="EXPLICIT", index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    review_status: Mapped[str] = mapped_column(String(25), default="PENDING_REVIEW", index=True)
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewer_note: Mapped[str] = mapped_column(Text, default="")
    epistemic: Mapped[str] = mapped_column(String(30), default="")
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    version = relationship("GraphVersion", back_populates="nodes")


class GraphEdge(TimestampMixin, Base):
    """Snapshot edge. edge_key is stable across regenerations so review survives rebuilds."""
    __tablename__ = "graph_edges"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    version_id: Mapped[str] = mapped_column(ForeignKey("graph_versions.id", ondelete="CASCADE"), index=True)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str] = mapped_column(String(36), index=True)
    edge_type: Mapped[str] = mapped_column(String(30), index=True)
    edge_key: Mapped[str] = mapped_column(String(700), index=True)
    source_node_id: Mapped[str] = mapped_column(ForeignKey("graph_nodes.id", ondelete="CASCADE"), index=True)
    target_node_id: Mapped[str] = mapped_column(ForeignKey("graph_nodes.id", ondelete="CASCADE"), index=True)
    origin: Mapped[str] = mapped_column(String(20), default="EXPLICIT", index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    review_status: Mapped[str] = mapped_column(String(25), default="PENDING_REVIEW", index=True)
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewer_note: Mapped[str] = mapped_column(Text, default="")
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), nullable=True, index=True)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quote_text: Mapped[str] = mapped_column(Text, default="")
    provenance: Mapped[dict] = mapped_column(JSON, default=dict)
    version = relationship("GraphVersion", back_populates="edges")


class GraphReviewOverride(TimestampMixin, Base):
    """Human decisions keyed by stable node/edge key + case, applied on every regeneration."""
    __tablename__ = "graph_review_overrides"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str] = mapped_column(String(36), index=True)
    target_kind: Mapped[str] = mapped_column(String(10), index=True)  # node|edge
    target_key: Mapped[str] = mapped_column(String(700), index=True)
    review_status: Mapped[str] = mapped_column(String(25), default="PENDING_REVIEW")
    corrected_label: Mapped[str] = mapped_column(Text, default="")
    reviewer_note: Mapped[str] = mapped_column(Text, default="")
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)

EVIDENCE_LINK_TYPES = ("SUPPORTS", "CHALLENGES", "CONTRADICTS_CANDIDATE",
                       "CONTEXTUAL", "NEUTRAL", "UNDETERMINED")
EVIDENCE_ORIGINS = ("EXPLICIT", "AI_SUGGESTED", "HUMAN")
EVIDENCE_VERSION_STATUS = ("CURRENT", "SUPERSEDED", "GENERATING", "FAILED", "STALE")
TIMELINE_VERSION_STATUS = ("CURRENT", "SUPERSEDED", "GENERATING", "FAILED", "STALE")
DATE_STATUSES = ("EXACT", "APPROXIMATE", "UNCERTAIN", "UNDATED")


class EvidenceMapVersion(TimestampMixin, Base):
    """One versioned evidence-to-claim snapshot. Same lifecycle as GraphVersion:
    one CURRENT row live, older successes SUPERSEDED, FAILED retained for audit."""
    __tablename__ = "evidence_map_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    version_number: Mapped[int] = mapped_column(Integer, default=1, index=True)
    status: Mapped[str] = mapped_column(String(20), default="GENERATING", index=True)
    run_ids: Mapped[list] = mapped_column(JSON, default=list)
    document_ids: Mapped[list] = mapped_column(JSON, default=list)
    claim_count: Mapped[int] = mapped_column(Integer, default=0)
    link_count: Mapped[int] = mapped_column(Integer, default=0)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    error_message: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    links = relationship("EvidenceLink", back_populates="version", cascade="all, delete-orphan")


class EvidenceLink(TimestampMixin, Base):
    """One claim↔evidence relationship in a snapshot. claim_id/evidence_ref_id are
    stable string refs into immutable intel rows (no FK: intel history is never
    rewritten). link_key is stable across regenerations so review survives."""
    __tablename__ = "evidence_links"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    version_id: Mapped[str] = mapped_column(ForeignKey("evidence_map_versions.id", ondelete="CASCADE"), index=True)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str] = mapped_column(String(36), index=True)
    link_key: Mapped[str] = mapped_column(String(700), index=True)
    claim_id: Mapped[str] = mapped_column(String(36), index=True)
    evidence_ref_id: Mapped[str] = mapped_column(String(36), index=True)
    relationship_type: Mapped[str] = mapped_column(String(30), index=True)
    direction: Mapped[str] = mapped_column(String(30), default="EVIDENCE_TO_CLAIM")
    origin: Mapped[str] = mapped_column(String(20), default="AI_SUGGESTED", index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    review_status: Mapped[str] = mapped_column(String(25), default="PENDING_REVIEW", index=True)
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewer_note: Mapped[str] = mapped_column(Text, default="")
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), nullable=True, index=True)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quote_text: Mapped[str] = mapped_column(Text, default="")
    provenance: Mapped[dict] = mapped_column(JSON, default=dict)
    claim_node_key: Mapped[str] = mapped_column(String(500), default="")
    evidence_node_key: Mapped[str] = mapped_column(String(500), default="")
    version = relationship("EvidenceMapVersion", back_populates="links")


class EvidenceLinkOverride(TimestampMixin, Base):
    """Human decisions keyed by stable link_key + case, re-applied on regeneration.
    Manual links are stored separately (see EvidenceManualLink) and merged in."""
    __tablename__ = "evidence_link_overrides"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str] = mapped_column(String(36), index=True)
    link_key: Mapped[str] = mapped_column(String(700), index=True)
    review_status: Mapped[str] = mapped_column(String(25), default="PENDING_REVIEW")
    relationship_type: Mapped[str] = mapped_column(String(30), default="")
    reviewer_note: Mapped[str] = mapped_column(Text, default="")
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class EvidenceManualLink(TimestampMixin, Base):
    """Human-identified claim↔evidence relationships. Case-scoped (not versioned);
    merged into every regenerated snapshot as HUMAN origin. Withdrawn, never deleted."""
    __tablename__ = "evidence_manual_links"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str] = mapped_column(String(36), index=True)
    claim_id: Mapped[str] = mapped_column(String(36), index=True)
    evidence_ref_id: Mapped[str] = mapped_column(String(36), index=True)
    relationship_type: Mapped[str] = mapped_column(String(30), default="SUPPORTS", index=True)
    reviewer_note: Mapped[str] = mapped_column(Text, default="")
    provenance: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE", index=True)  # ACTIVE|WITHDRAWN
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class TimelineVersion(TimestampMixin, Base):
    """One versioned chronological snapshot over Phase 3 events. Same lifecycle as
    GraphVersion/EvidenceMapVersion."""
    __tablename__ = "timeline_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    version_number: Mapped[int] = mapped_column(Integer, default=1, index=True)
    status: Mapped[str] = mapped_column(String(20), default="GENERATING", index=True)
    run_ids: Mapped[list] = mapped_column(JSON, default=list)
    document_ids: Mapped[list] = mapped_column(JSON, default=list)
    event_count: Mapped[int] = mapped_column(Integer, default=0)
    conflict_count: Mapped[int] = mapped_column(Integer, default=0)
    undated_count: Mapped[int] = mapped_column(Integer, default=0)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    error_message: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    entries = relationship("TimelineEntry", back_populates="version", cascade="all, delete-orphan")
    conflicts = relationship("TimelineConflict", back_populates="version", cascade="all, delete-orphan")


class TimelineEntry(TimestampMixin, Base):
    """One event in a snapshot. Occurrence-date columns are verbatim copies of the
    intel record (or a human correction); document_date is the source document's
    own timestamp and is never used for ordering. entry_key is stable so review
    and date corrections survive regeneration."""
    __tablename__ = "timeline_entries"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    version_id: Mapped[str] = mapped_column(ForeignKey("timeline_versions.id", ondelete="CASCADE"), index=True)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str] = mapped_column(String(36), index=True)
    entry_key: Mapped[str] = mapped_column(String(500), index=True)
    event_id: Mapped[str] = mapped_column(String(36), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    event_category: Mapped[str] = mapped_column(String(40), default="other", index=True)
    date_as_written: Mapped[str] = mapped_column(String(200), default="")
    normalized_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    date_precision: Mapped[str] = mapped_column(String(20), default="unknown", index=True)
    date_status: Mapped[str] = mapped_column(String(20), default="UNDATED", index=True)
    sort_key: Mapped[str] = mapped_column(String(30), default="~~~~", index=True)
    document_date: Mapped[str | None] = mapped_column(String(30), nullable=True)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), nullable=True, index=True)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quote_text: Mapped[str] = mapped_column(Text, default="")
    extraction_run_id: Mapped[str] = mapped_column(String(36), default="", index=True)
    entities: Mapped[list] = mapped_column(JSON, default=list)
    related_claim_ids: Mapped[list] = mapped_column(JSON, default=list)
    related_evidence_ids: Mapped[list] = mapped_column(JSON, default=list)
    origin: Mapped[str] = mapped_column(String(20), default="EXPLICIT", index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    review_status: Mapped[str] = mapped_column(String(25), default="PENDING_REVIEW", index=True)
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewer_note: Mapped[str] = mapped_column(Text, default="")
    conflict_group_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    graph_node_key: Mapped[str] = mapped_column(String(500), default="")
    provenance: Mapped[dict] = mapped_column(JSON, default=dict)
    version = relationship("TimelineVersion", back_populates="entries")


class TimelineConflict(TimestampMixin, Base):
    """A potential date conflict between entries in one snapshot. Review flag only:
    both statements preserved, neither date selected as correct."""
    __tablename__ = "timeline_conflicts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    version_id: Mapped[str] = mapped_column(ForeignKey("timeline_versions.id", ondelete="CASCADE"), index=True)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str] = mapped_column(String(36), index=True)
    conflict_group_id: Mapped[str] = mapped_column(String(36), index=True)
    entry_ids: Mapped[list] = mapped_column(JSON, default=list)
    reason: Mapped[str] = mapped_column(Text, default="")
    statements: Mapped[list] = mapped_column(JSON, default=list)
    review_status: Mapped[str] = mapped_column(String(25), default="PENDING_REVIEW", index=True)
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewer_note: Mapped[str] = mapped_column(Text, default="")
    version = relationship("TimelineVersion", back_populates="conflicts")


class TimelineEntryOverride(TimestampMixin, Base):
    """Human review + date corrections keyed by stable entry_key, re-applied on
    every regeneration. Original intel is never rewritten."""
    __tablename__ = "timeline_entry_overrides"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str] = mapped_column(String(36), index=True)
    entry_key: Mapped[str] = mapped_column(String(500), index=True)
    review_status: Mapped[str] = mapped_column(String(25), default="PENDING_REVIEW")
    corrected_date_as_written: Mapped[str] = mapped_column(String(200), default="")
    corrected_normalized_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    corrected_precision: Mapped[str] = mapped_column(String(20), default="")
    reviewer_note: Mapped[str] = mapped_column(Text, default="")
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    user_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    case_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(100), index=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    # reserved for future composite queries
    _n: Mapped[int] = mapped_column(Integer, default=0)


# ---------------------------------------------------------------------------
# Phase 7 — Indian Legal Research Engine.
#
# The legal corpus (sources, statutes, judgments) is GLOBAL read-only material:
# it is shared across organizations because a statute means the same thing for
# every tenant. Tenant isolation applies to RESEARCH ACTIVITY (queries, reports,
# saved authorities), which always carry organization_id/case_id. Corpus rows
# never store tenant data. Fixture rows ingested for tests/dev carry
# is_fixture=True and are never presented as live authorities.
# ---------------------------------------------------------------------------

LEGAL_SOURCE_CATEGORIES = ("legislation", "gazette", "court", "ministry", "repository", "commercial")
LEGAL_COURTS = ("SUPREME_COURT", "HIGH_COURT", "DISTRICT_COURT", "TRIBUNAL", "OTHER")
LEGAL_RELATIONSHIPS = ("REPLACED_BY", "AMENDED_BY", "CORRESPONDS_TO", "REPEALED_BY",
                        "COMMENCED_BY", "INTERPRETED_BY")
PRECEDENT_RELATIONSHIPS = ("FOLLOWED", "DISTINGUISHED", "OVERRULED", "REVERSED",
                           "REFERRED_TO", "APPROVED", "CONSIDERED", "RELIED_UPON")
PRECEDENT_CANDIDATE = "CANDIDATE"
VERIFICATION_STATUSES = ("VERIFIED", "UNVERIFIED", "CANDIDATE", "FAILED")
PROPOSITION_ORIGINS = ("COURT_HOLDING", "OBSERVATION", "PARTY_ARGUMENT", "BACKGROUND",
                       "PROCEDURAL", "DICTA_CANDIDATE", "REQUIRES_VERIFICATION")
RESEARCH_JOB_STATUS = ("QUEUED", "RUNNING", "COMPLETED", "FAILED")


class LegalSource(TimestampMixin, Base):
    """Configurable source registry. One row per upstream authority."""
    __tablename__ = "legal_sources"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    source_key: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(300))
    category: Mapped[str] = mapped_column(String(30), default="repository", index=True)
    jurisdiction: Mapped[str] = mapped_column(String(100), default="IN")
    court: Mapped[str] = mapped_column(String(200), default="")
    official: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    access_method: Mapped[str] = mapped_column(String(50), default="manual")
    base_url: Mapped[str] = mapped_column(String(500), default="")
    licensing: Mapped[dict] = mapped_column(JSON, default=dict)
    attribution: Mapped[str] = mapped_column(Text, default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    health: Mapped[str] = mapped_column(String(30), default="unknown", index=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sync_error: Mapped[str] = mapped_column(Text, default="")
    meta: Mapped[dict] = mapped_column(JSON, default=dict)


class Statute(TimestampMixin, Base):
    __tablename__ = "statutes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("legal_sources.id"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(500), index=True)
    short_title: Mapped[str] = mapped_column(String(300), default="", index=True)
    act_number: Mapped[str] = mapped_column(String(100), default="", index=True)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    enactment_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    commencement_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    issuing_authority: Mapped[str] = mapped_column(String(300), default="")
    jurisdiction: Mapped[str] = mapped_column(String(100), default="IN")
    official_source_url: Mapped[str] = mapped_column(String(800), default="")
    source_doc_ref: Mapped[str] = mapped_column(String(500), default="")
    status: Mapped[str] = mapped_column(String(40), default="in_force", index=True)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    checksum: Mapped[str] = mapped_column(String(64), default="", index=True)
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)


class StatutoryVersion(TimestampMixin, Base):
    """One historical text of a statute. Never overwritten; new text = new row."""
    __tablename__ = "statutory_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    statute_id: Mapped[str] = mapped_column(ForeignKey("statutes.id", ondelete="CASCADE"), index=True)
    version_label: Mapped[str] = mapped_column(String(200), default="")
    text: Mapped[str] = mapped_column(Text, default="")
    effective_from: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    effective_to: Mapped[str | None] = mapped_column(String(20), nullable=True)
    amendment_source: Mapped[str] = mapped_column(String(500), default="")
    commencement_notification: Mapped[str] = mapped_column(String(500), default="")
    verification_status: Mapped[str] = mapped_column(String(20), default="UNVERIFIED", index=True)
    checksum: Mapped[str] = mapped_column(String(64), default="", index=True)
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)


class StatutoryProvision(TimestampMixin, Base):
    __tablename__ = "statutory_provisions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    statute_id: Mapped[str] = mapped_column(ForeignKey("statutes.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str | None] = mapped_column(ForeignKey("statutory_versions.id"), nullable=True, index=True)
    section_number: Mapped[str] = mapped_column(String(100), index=True)
    heading: Mapped[str] = mapped_column(String(500), default="")
    provision_text: Mapped[str] = mapped_column(Text, default="")
    subsections: Mapped[list] = mapped_column(JSON, default=list)
    commencement_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    effective_from: Mapped[str | None] = mapped_column(String(20), nullable=True)
    effective_to: Mapped[str | None] = mapped_column(String(20), nullable=True)
    amendment_history: Mapped[list] = mapped_column(JSON, default=list)
    repeal_info: Mapped[str] = mapped_column(Text, default="")
    official_source_ref: Mapped[str] = mapped_column(String(800), default="")
    verification_status: Mapped[str] = mapped_column(String(20), default="UNVERIFIED", index=True)
    checksum: Mapped[str] = mapped_column(String(64), default="", index=True)
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)
    tsv: Mapped[str | None] = mapped_column(TSVector, nullable=True)


class StatuteRelationship(TimestampMixin, Base):
    """Typed links between statutes/provisions (REPLACED_BY, CORRESPONDS_TO, ...)."""
    __tablename__ = "statute_relationships"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    from_statute_id: Mapped[str] = mapped_column(ForeignKey("statutes.id", ondelete="CASCADE"), index=True)
    from_provision_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    to_statute_id: Mapped[str] = mapped_column(ForeignKey("statutes.id", ondelete="CASCADE"), index=True)
    to_provision_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    relationship_type: Mapped[str] = mapped_column(String(30), index=True)
    basis: Mapped[str] = mapped_column(Text, default="")
    source_ref: Mapped[str] = mapped_column(String(800), default="")
    verification_status: Mapped[str] = mapped_column(String(20), default="CANDIDATE", index=True)
    effective_date: Mapped[str | None] = mapped_column(String(20), nullable=True)


class Judgment(TimestampMixin, Base):
    __tablename__ = "judgments"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("legal_sources.id"), nullable=True, index=True)
    case_title: Mapped[str] = mapped_column(String(500), index=True)
    court: Mapped[str] = mapped_column(String(300), index=True)
    court_level: Mapped[str] = mapped_column(String(30), default="OTHER", index=True)
    bench: Mapped[str] = mapped_column(String(500), default="")
    case_number: Mapped[str] = mapped_column(String(300), default="", index=True)
    judgment_date: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    neutral_citation: Mapped[str] = mapped_column(String(300), default="", index=True)
    reported_citation: Mapped[str] = mapped_column(String(300), default="", index=True)
    parties: Mapped[list] = mapped_column(JSON, default=list)
    statutes_cited: Mapped[list] = mapped_column(JSON, default=list)
    source_url: Mapped[str] = mapped_column(String(800), default="")
    source_doc_ref: Mapped[str] = mapped_column(String(500), default="")
    source_type: Mapped[str] = mapped_column(String(30), default="official", index=True)
    verification_status: Mapped[str] = mapped_column(String(20), default="UNVERIFIED", index=True)
    verification_note: Mapped[str] = mapped_column(Text, default="")
    checksum: Mapped[str] = mapped_column(String(64), default="", index=True)
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    full_text: Mapped[str] = mapped_column(Text, default="")
    tsv: Mapped[str | None] = mapped_column(TSVector, nullable=True)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)


class JudgmentParagraph(TimestampMixin, Base):
    __tablename__ = "judgment_paragraphs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    judgment_id: Mapped[str] = mapped_column(ForeignKey("judgments.id", ondelete="CASCADE"), index=True)
    para_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
    para_text: Mapped[str] = mapped_column(Text, default="")
    source_page: Mapped[str | None] = mapped_column(String(50), nullable=True)
    source_url: Mapped[str] = mapped_column(String(800), default="")
    extraction_method: Mapped[str] = mapped_column(String(40), default="manual")
    extraction_confidence: Mapped[float] = mapped_column(Float, default=0.5)
    checksum: Mapped[str] = mapped_column(String(64), default="")


class JudgmentCitation(TimestampMixin, Base):
    """Precedent edge. Target may be an ingested judgment or a bare citation string."""
    __tablename__ = "judgment_citations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    from_judgment_id: Mapped[str] = mapped_column(ForeignKey("judgments.id", ondelete="CASCADE"), index=True)
    to_judgment_id: Mapped[str | None] = mapped_column(ForeignKey("judgments.id"), nullable=True, index=True)
    to_citation: Mapped[str] = mapped_column(String(300), default="")
    relationship: Mapped[str] = mapped_column(String(30), default="REFERRED_TO", index=True)
    evidence_quote: Mapped[str] = mapped_column(Text, default="")
    verification_status: Mapped[str] = mapped_column(String(20), default="CANDIDATE", index=True)


class LegalTopic(TimestampMixin, Base):
    __tablename__ = "legal_topics"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(300), unique=True, index=True)
    description: Mapped[str] = mapped_column(Text, default="")


class LegalProposition(TimestampMixin, Base):
    __tablename__ = "legal_propositions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    topic_id: Mapped[str | None] = mapped_column(ForeignKey("legal_topics.id"), nullable=True, index=True)
    statement: Mapped[str] = mapped_column(Text, default="")
    judgment_id: Mapped[str | None] = mapped_column(ForeignKey("judgments.id"), nullable=True, index=True)
    paragraph_id: Mapped[str | None] = mapped_column(ForeignKey("judgment_paragraphs.id"), nullable=True)
    provision_id: Mapped[str | None] = mapped_column(ForeignKey("statutory_provisions.id"), nullable=True)
    origin: Mapped[str] = mapped_column(String(30), default="REQUIRES_VERIFICATION", index=True)
    verification_status: Mapped[str] = mapped_column(String(20), default="CANDIDATE", index=True)
    quote_text: Mapped[str] = mapped_column(Text, default="")
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)


class LegalDocumentEmbedding(Base):
    __tablename__ = "legal_document_embeddings"
    __table_args__ = (UniqueConstraint("owner_kind", "owner_id", "model", name="uq_legal_emb_owner_model"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_kind: Mapped[str] = mapped_column(String(30), index=True)
    owner_id: Mapped[str] = mapped_column(String(36), index=True)
    source_text_hash: Mapped[str] = mapped_column(String(64), default="")
    source_version: Mapped[str] = mapped_column(String(100), default="")
    model: Mapped[str] = mapped_column(String(100), index=True)
    dim: Mapped[int] = mapped_column(Integer)
    embedding: Mapped[list] = mapped_column(Vector)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class LegalResearchQuery(TimestampMixin, Base):
    __tablename__ = "legal_research_queries"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str | None] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), nullable=True, index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    question: Mapped[str] = mapped_column(Text, default="")
    filters: Mapped[dict] = mapped_column(JSON, default=dict)
    case_context: Mapped[dict] = mapped_column(JSON, default=dict)
    as_of_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="COMPLETED", index=True)


class LegalResearchReport(TimestampMixin, Base):
    """Persisted grounded answer. Citations snapshot retrieved rows; never LLM memory."""
    __tablename__ = "legal_research_reports"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    query_id: Mapped[str] = mapped_column(ForeignKey("legal_research_queries.id", ondelete="CASCADE"), index=True)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str | None] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), nullable=True, index=True)
    synthesis: Mapped[str] = mapped_column(Text, default="")
    sources: Mapped[list] = mapped_column(JSON, default=list)
    passages: Mapped[list] = mapped_column(JSON, default=list)
    citations: Mapped[list] = mapped_column(JSON, default=list)
    statutes_used: Mapped[list] = mapped_column(JSON, default=list)
    research_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    verification: Mapped[dict] = mapped_column(JSON, default=dict)
    limitations: Mapped[list] = mapped_column(JSON, default=list)
    gaps: Mapped[list] = mapped_column(JSON, default=list)
    engine: Mapped[str] = mapped_column(String(60), default="extractive_v1")
    meta: Mapped[dict] = mapped_column(JSON, default=dict)


class CaseSavedAuthority(TimestampMixin, Base):
    """Lawyer-saved link between a case and an external authority. External rows
    stay external: this link never copies authority text into case evidence."""
    __tablename__ = "case_saved_authorities"
    __table_args__ = (UniqueConstraint("case_id", "authority_kind", "authority_id", name="uq_case_authority"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    authority_kind: Mapped[str] = mapped_column(String(30), index=True)
    authority_id: Mapped[str] = mapped_column(String(36), index=True)
    note: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class LegalSourceSyncJob(TimestampMixin, Base):
    __tablename__ = "legal_source_sync_jobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    source_id: Mapped[str] = mapped_column(ForeignKey("legal_sources.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="QUEUED", index=True)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    error_message: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# ---------------------------------------------------------------------------
# Phase 8 — Citation Lab.
#
# Verification metadata lives here; the legal corpus itself is NOT duplicated.
# Authority records (judgments, statutes, paragraphs) are referenced by id and
# FROZEN into snapshots on every run, so a later corpus change can never
# silently rewrite a historical verification. Automated results are append-only
# and never overwritten by human review: review lives in separate rows.
# ---------------------------------------------------------------------------

CITATION_DIMENSIONS = ("EXISTENCE", "IDENTITY", "SOURCE", "QUOTATION",
                       "PROPOSITION", "TRACEABILITY")
CITATION_OVERALL = ("VERIFIED", "VERIFIED_WITH_LIMITATIONS", "PARTIALLY_VERIFIED",
                    "FAILED_VERIFICATION", "AMBIGUOUS", "INSUFFICIENT_SOURCE",
                    "PENDING_REVIEW", "SOURCE_UNAVAILABLE")
CITATION_REVIEW = ("PENDING_REVIEW", "ACCEPTED", "REJECTED", "CORRECTED", "NEEDS_RESEARCH")
CITATION_ACTIONS = ("accept", "reject", "correct", "needs_research")


class CitationCheck(TimestampMixin, Base):
    """One verification request: a single manual citation or a document/text
    extraction batch (items carry the per-citation detail)."""
    __tablename__ = "citation_checks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str | None] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), nullable=True, index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    source_kind: Mapped[str] = mapped_column(String(20), default="manual", index=True)  # manual|text|document|report
    submitted_text: Mapped[str] = mapped_column(Text, default="")
    parsed: Mapped[dict] = mapped_column(JSON, default=dict)
    supplied_proposition: Mapped[str] = mapped_column(Text, default="")
    supplied_quotation: Mapped[str] = mapped_column(Text, default="")
    authority_kind: Mapped[str] = mapped_column(String(20), default="judgment", index=True)  # judgment|statute
    report_id: Mapped[str | None] = mapped_column(ForeignKey("legal_research_reports.id"), nullable=True, index=True)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"), nullable=True, index=True)
    overall_status: Mapped[str] = mapped_column(String(30), default="PENDING_REVIEW", index=True)
    review_status: Mapped[str] = mapped_column(String(20), default="PENDING_REVIEW", index=True)
    fixture_backed: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    snapshots: Mapped[dict] = mapped_column(JSON, default=dict)
    version_number: Mapped[int] = mapped_column(Integer, default=1)
    items = relationship("CitationCheckItem", back_populates="check", cascade="all, delete-orphan")


class CitationCheckItem(TimestampMixin, Base):
    """One extracted citation inside a batch check. Manual single-citation
    checks carry exactly one item at index 0."""
    __tablename__ = "citation_check_items"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    check_id: Mapped[str] = mapped_column(ForeignKey("citation_checks.id", ondelete="CASCADE"), index=True)
    item_index: Mapped[int] = mapped_column(Integer, default=0)
    char_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    char_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    submitted_quote: Mapped[str] = mapped_column(Text, default="")
    parsed: Mapped[dict] = mapped_column(JSON, default=dict)
    authority_kind: Mapped[str] = mapped_column(String(20), default="judgment")
    authority_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    overall_status: Mapped[str] = mapped_column(String(30), default="PENDING_REVIEW", index=True)
    review_status: Mapped[str] = mapped_column(String(20), default="PENDING_REVIEW", index=True)
    check = relationship("CitationCheck", back_populates="items")


class CitationDimensionResult(TimestampMixin, Base):
    """One dimension outcome. Append-only: reruns insert new rows under a new
    check version; old rows are never mutated."""
    __tablename__ = "citation_dimension_results"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    check_id: Mapped[str] = mapped_column(ForeignKey("citation_checks.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[str | None] = mapped_column(ForeignKey("citation_check_items.id", ondelete="CASCADE"), nullable=True, index=True)
    version_number: Mapped[int] = mapped_column(Integer, default=1, index=True)
    dimension: Mapped[str] = mapped_column(String(20), index=True)
    outcome: Mapped[str] = mapped_column(String(40), index=True)
    explanation: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    method: Mapped[str] = mapped_column(String(60), default="")
    provider: Mapped[str] = mapped_column(String(60), default="")
    review_status: Mapped[str] = mapped_column(String(20), default="PENDING_REVIEW", index=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CitationMismatch(TimestampMixin, Base):
    __tablename__ = "citation_mismatches"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    check_id: Mapped[str] = mapped_column(ForeignKey("citation_checks.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[str | None] = mapped_column(ForeignKey("citation_check_items.id", ondelete="CASCADE"), nullable=True, index=True)
    version_number: Mapped[int] = mapped_column(Integer, default=1)
    dimension: Mapped[str] = mapped_column(String(20), default="IDENTITY")
    field: Mapped[str] = mapped_column(String(100), default="")
    supplied: Mapped[str] = mapped_column(Text, default="")
    retrieved: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(40), default="mismatch")  # mismatch|missing|ambiguous


class CitationPropositionAssessment(TimestampMixin, Base):
    """Standalone proposition verdict so it stays reviewable apart from the
    dimension row. One row per item per version (append-only)."""
    __tablename__ = "citation_proposition_assessments"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    check_id: Mapped[str] = mapped_column(ForeignKey("citation_checks.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[str | None] = mapped_column(ForeignKey("citation_check_items.id", ondelete="CASCADE"), nullable=True, index=True)
    version_number: Mapped[int] = mapped_column(Integer, default=1)
    assessment: Mapped[str] = mapped_column(String(40), index=True)
    reasoning: Mapped[str] = mapped_column(Text, default="")
    supporting_passages: Mapped[list] = mapped_column(JSON, default=list)
    contradicting_passages: Mapped[list] = mapped_column(JSON, default=list)
    qualifications: Mapped[list] = mapped_column(JSON, default=list)
    origin_label: Mapped[str] = mapped_column(String(40), default="")
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    method: Mapped[str] = mapped_column(String(60), default="")


class CitationReviewDecision(TimestampMixin, Base):
    """Append-only human decisions. Automated rows are never edited in place."""
    __tablename__ = "citation_review_decisions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    check_id: Mapped[str] = mapped_column(ForeignKey("citation_checks.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[str | None] = mapped_column(ForeignKey("citation_check_items.id", ondelete="CASCADE"), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(20), index=True)
    dimension: Mapped[str | None] = mapped_column(String(20), nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    corrected_citation: Mapped[dict] = mapped_column(JSON, default=dict)
    reviewer_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class CitationCheckVersion(TimestampMixin, Base):
    """Frozen per-run record: overall status + full dimension snapshot."""
    __tablename__ = "citation_check_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    check_id: Mapped[str] = mapped_column(ForeignKey("citation_checks.id", ondelete="CASCADE"), index=True)
    version_number: Mapped[int] = mapped_column(Integer, index=True)
    overall_status: Mapped[str] = mapped_column(String(30), default="PENDING_REVIEW")
    results_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    trigger: Mapped[str] = mapped_column(String(40), default="create")
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


# ---------------------------------------------------------------------------
# Phase 9 — Courtroom Arena.
#
# Adversarial simulation metadata lives here; case intelligence, research and
# citations are referenced by id and FROZEN into context snapshots, so later
# case changes can never silently rewrite a historical simulation. Agent
# outputs are append-only rows; nothing is ever edited in place.
# ---------------------------------------------------------------------------

ARENA_SIM_TYPES = ("full_case", "issue", "stress_test", "cross_exam",
                   "adverse_precedent", "evidence_challenge", "hearing_prep",
                   "statute_challenge")
ARENA_STATUS = ("DRAFT", "QUEUED", "RUNNING", "PAUSED", "COMPLETED",
                "FAILED", "CANCELLED")
ARENA_ROLES = ("opposing_counsel", "bench_judge", "redteam_critic",
               "courtroom_coach", "user", "system")
ARENA_RUN_STATUS = ("QUEUED", "RUNNING", "COMPLETED", "FAILED", "TIMED_OUT",
                    "CANCELLED", "SKIPPED")


class ArenaSimulation(TimestampMixin, Base):
    """One courtroom preparation simulation for a case."""
    __tablename__ = "arena_simulations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    sim_type: Mapped[str] = mapped_column(String(30), default="full_case", index=True)
    title: Mapped[str] = mapped_column(String(300), default="")
    status: Mapped[str] = mapped_column(String(20), default="DRAFT", index=True)
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    issues: Mapped[list] = mapped_column(JSON, default=list)
    progress: Mapped[dict] = mapped_column(JSON, default=dict)
    error_message: Mapped[str] = mapped_column(Text, default="")
    context_version: Mapped[int] = mapped_column(Integer, default=0)
    cancelled_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class ArenaContextSnapshot(TimestampMixin, Base):
    """Frozen bounded context package for one simulation version. Immutable."""
    __tablename__ = "arena_context_snapshots"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    simulation_id: Mapped[str] = mapped_column(ForeignKey("arena_simulations.id", ondelete="CASCADE"), index=True)
    version_number: Mapped[int] = mapped_column(Integer, index=True)
    package: Mapped[dict] = mapped_column(JSON, default=dict)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class ArenaAgentRun(TimestampMixin, Base):
    """One agent execution. Append-only: retries/follow-ups insert new rows."""
    __tablename__ = "arena_agent_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    simulation_id: Mapped[str] = mapped_column(ForeignKey("arena_simulations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(30), index=True)
    round_number: Mapped[int] = mapped_column(Integer, default=1, index=True)
    turn_kind: Mapped[str] = mapped_column(String(30), default="opening")  # opening|followup|interactive|cross_review
    status: Mapped[str] = mapped_column(String(20), default="QUEUED", index=True)
    output: Mapped[dict] = mapped_column(JSON, default=dict)
    error_message: Mapped[str] = mapped_column(Text, default="")
    elapsed_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    engine: Mapped[str] = mapped_column(String(60), default="deterministic_v1")
    context_version: Mapped[int] = mapped_column(Integer, default=1)


class ArenaMessage(TimestampMixin, Base):
    """Persisted conversation turn: user or agent."""
    __tablename__ = "arena_messages"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    simulation_id: Mapped[str] = mapped_column(ForeignKey("arena_simulations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(30), index=True)
    turn_number: Mapped[int] = mapped_column(Integer, index=True)
    text: Mapped[str] = mapped_column(Text, default="")
    sources: Mapped[list] = mapped_column(JSON, default=list)
    agent_run_id: Mapped[str | None] = mapped_column(ForeignKey("arena_agent_runs.id", ondelete="SET NULL"), nullable=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class ArenaFinding(TimestampMixin, Base):
    """One structured preparation finding. hypothetical=True means the point is
    an AI-generated possibility, not a sourced fact."""
    __tablename__ = "arena_findings"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    simulation_id: Mapped[str] = mapped_column(ForeignKey("arena_simulations.id", ondelete="CASCADE"), index=True)
    agent_role: Mapped[str] = mapped_column(String(30), index=True)
    category: Mapped[str] = mapped_column(String(40), index=True)
    title: Mapped[str] = mapped_column(String(300), default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    claim_ids: Mapped[list] = mapped_column(JSON, default=list)
    evidence_refs: Mapped[list] = mapped_column(JSON, default=list)
    authority_refs: Mapped[list] = mapped_column(JSON, default=list)
    hypothetical: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    verification_status: Mapped[str] = mapped_column(String(30), default="UNVERIFIED")
    agent_run_id: Mapped[str | None] = mapped_column(ForeignKey("arena_agent_runs.id", ondelete="SET NULL"), nullable=True)


class ArenaSourceRef(TimestampMixin, Base):
    """Inspectable source pointer recorded by an agent run. ref_id is validated
    against the frozen context; available=False marks a limitation, never a
    silent substitution."""
    __tablename__ = "arena_source_refs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    simulation_id: Mapped[str] = mapped_column(ForeignKey("arena_simulations.id", ondelete="CASCADE"), index=True)
    agent_run_id: Mapped[str | None] = mapped_column(ForeignKey("arena_agent_runs.id", ondelete="SET NULL"), nullable=True)
    kind: Mapped[str] = mapped_column(String(30), index=True)
    ref_id: Mapped[str] = mapped_column(String(36), index=True)
    label: Mapped[str] = mapped_column(String(500), default="")
    locator: Mapped[str] = mapped_column(String(200), default="")
    available: Mapped[bool] = mapped_column(Boolean, default=True)


class ArenaReport(TimestampMixin, Base):
    """Versioned final preparation report. Regeneration inserts a new row."""
    __tablename__ = "arena_reports"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    simulation_id: Mapped[str] = mapped_column(ForeignKey("arena_simulations.id", ondelete="CASCADE"), index=True)
    version_number: Mapped[int] = mapped_column(Integer, index=True)
    sections: Mapped[dict] = mapped_column(JSON, default=dict)
    generated_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class CaseReport(TimestampMixin, Base):
    """Phase 10: a report thread for one case (full prep, evidence-only, ...).
    Versions are immutable rows; the thread only tracks the latest pointer."""
    __tablename__ = "case_reports"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    report_type: Mapped[str] = mapped_column(String(40), default="full_preparation", index=True)
    title: Mapped[str] = mapped_column(String(300), default="")
    status: Mapped[str] = mapped_column(String(20), default="DRAFT", index=True)  # DRAFT|QUEUED|GENERATING|COMPLETED|FAILED|CANCELLED
    latest_version_number: Mapped[int] = mapped_column(Integer, default=0)
    stale: Mapped[bool] = mapped_column(Boolean, default=False)
    error_message: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class ReportVersion(TimestampMixin, Base):
    """Phase 10: one immutable generation. Artifacts live in object storage;
    config + source snapshot + fingerprint are persisted for audit and regen."""
    __tablename__ = "report_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    report_id: Mapped[str] = mapped_column(ForeignKey("case_reports.id", ondelete="CASCADE"), index=True)
    organization_id: Mapped[str] = mapped_column(String(36), index=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    version_number: Mapped[int] = mapped_column(Integer, index=True)
    status: Mapped[str] = mapped_column(String(20), default="GENERATING", index=True)  # GENERATING|COMPLETED|FAILED|CANCELLED
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    config_hash: Mapped[str] = mapped_column(String(64), default="", index=True)
    source_fingerprint: Mapped[str] = mapped_column(String(64), default="")
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    section_order: Mapped[list] = mapped_column(JSON, default=list)
    pdf_key: Mapped[str] = mapped_column(String(500), default="")
    docx_key: Mapped[str] = mapped_column(String(500), default="")
    pdf_sha256: Mapped[str] = mapped_column(String(64), default="")
    docx_sha256: Mapped[str] = mapped_column(String(64), default="")
    pdf_pages: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str] = mapped_column(Text, default="")
    generated_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
