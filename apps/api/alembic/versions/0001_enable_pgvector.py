"""enable pgvector"""
revision = "0001"
down_revision = None
from alembic import op


def upgrade(): op.execute("CREATE EXTENSION IF NOT EXISTS vector")
def downgrade(): op.execute("DROP EXTENSION IF EXISTS vector")
