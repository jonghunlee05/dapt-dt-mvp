"""add document AST parser metadata

Revision ID: 202607110002
Revises: 202607070001
Create Date: 2026-07-11
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "202607110002"
down_revision = "202607070001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "document_ast",
        sa.Column(
            "parser_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.alter_column("document_ast", "parser_metadata", server_default=None)


def downgrade() -> None:
    op.drop_column("document_ast", "parser_metadata")
