"""Add a private capability token to customer upload sessions."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0003_upload_token"
down_revision = "0002_upload_policy"
branch_labels = None
depends_on = None

def upgrade():
    columns = {column["name"] for column in inspect(op.get_bind()).get_columns("uploads")}
    if "upload_token_hash" not in columns:
        op.add_column("uploads", sa.Column("upload_token_hash", sa.String(length=64), nullable=True))
        op.create_index("ix_uploads_upload_token_hash", "uploads", ["upload_token_hash"], unique=True)

def downgrade():
    columns = {column["name"] for column in inspect(op.get_bind()).get_columns("uploads")}
    if "upload_token_hash" in columns:
        op.drop_index("ix_uploads_upload_token_hash", table_name="uploads")
        op.drop_column("uploads", "upload_token_hash")
