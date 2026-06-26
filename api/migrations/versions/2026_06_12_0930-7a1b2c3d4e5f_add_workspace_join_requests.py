"""add workspace_join_requests table

Revision ID: 7a1b2c3d4e5f
Revises: 8d4c2a1b9f03
Create Date: 2026-06-12 09:30:00.000000

"""

import sqlalchemy as sa
from alembic import op

import models

# revision identifiers, used by Alembic.
revision = "7a1b2c3d4e5f"
down_revision = "8d4c2a1b9f03"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "workspace_join_requests",
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("account_id", models.types.StringUUID(), nullable=False),
        sa.Column("tenant_id", models.types.StringUUID(), nullable=False),
        sa.Column("requested_role", sa.String(length=16), nullable=False, server_default=sa.text("'normal'")),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column("note", models.types.LongText(), nullable=True),
        sa.Column("reject_reason", models.types.LongText(), nullable=True),
        sa.Column("reviewed_by", models.types.StringUUID(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="workspace_join_request_pkey"),
    )
    with op.batch_alter_table("workspace_join_requests", schema=None) as batch_op:
        batch_op.create_index("workspace_join_request_account_idx", ["account_id"], unique=False)
        batch_op.create_index("workspace_join_request_tenant_idx", ["tenant_id"], unique=False)
        batch_op.create_index("workspace_join_request_status_idx", ["status"], unique=False)
        batch_op.create_index(
            "workspace_join_request_tenant_status_idx", ["tenant_id", "status"], unique=False
        )


def downgrade():
    with op.batch_alter_table("workspace_join_requests", schema=None) as batch_op:
        batch_op.drop_index("workspace_join_request_tenant_status_idx")
        batch_op.drop_index("workspace_join_request_status_idx")
        batch_op.drop_index("workspace_join_request_tenant_idx")
        batch_op.drop_index("workspace_join_request_account_idx")
    op.drop_table("workspace_join_requests")
