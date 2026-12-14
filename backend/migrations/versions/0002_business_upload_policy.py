"""Add per-business upload policy settings."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0002_upload_policy"
down_revision = "0001_initial"
branch_labels = None
depends_on = None

def upgrade():
    columns = {column["name"] for column in inspect(op.get_bind()).get_columns("businesses")}
    if "max_file_mb" not in columns:
        op.add_column("businesses", sa.Column("max_file_mb", sa.Integer(), nullable=False, server_default="50"))
    if "max_files" not in columns:
        op.add_column("businesses", sa.Column("max_files", sa.Integer(), nullable=False, server_default="10"))
    if "allowed_extensions" not in columns:
        op.add_column("businesses", sa.Column("allowed_extensions", sa.String(length=500), nullable=False, server_default="jpg,jpeg,png,webp,gif,pdf,doc,docx,xlsx,txt,mp4,webm,mov"))

def downgrade():
    columns = {column["name"] for column in inspect(op.get_bind()).get_columns("businesses")}
    for name in ("allowed_extensions", "max_files", "max_file_mb"):
        if name in columns:
            op.drop_column("businesses", name)
