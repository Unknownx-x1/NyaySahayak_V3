"""Keep full structured retrieval keys in answer citations."""
from alembic import op
import sqlalchemy as sa

revision = "0012"
down_revision = "0011"


def upgrade():
    op.alter_column("answer_citations", "chunk_id", existing_type=sa.String(36),
                    type_=sa.String(128))


def downgrade():
    # PostgreSQL refuses to shrink the column if doing so would lose data.
    op.alter_column("answer_citations", "chunk_id", existing_type=sa.String(128),
                    type_=sa.String(36))
