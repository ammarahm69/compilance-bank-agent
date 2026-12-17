"""Convert enum-backed complaint fields from VARCHAR to PostgreSQL ENUM.

Revision ID: 0002
Revises: 0001
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


complaintcategory = postgresql.ENUM(
    "card_fraud",
    "failed_transaction",
    "loan_query",
    "account_access",
    "service_issue",
    "other",
    name="complaintcategory",
    create_type=False,
)
urgencylevel = postgresql.ENUM(
    "low", "medium", "high", "critical",
    name="urgencylevel",
    create_type=False,
)
complaintstatus = postgresql.ENUM(
    "pending",
    "processing",
    "awaiting_approval",
    "auto_resolved",
    "resolved",
    "rejected",
    name="complaintstatus",
    create_type=False,
)
routingteam = postgresql.ENUM(
    "fraud", "payments", "lending", "support",
    name="routingteam",
    create_type=False,
)
approvalstatus = postgresql.ENUM(
    "pending", "approved", "rejected",
    name="approvalstatus",
    create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    for enum_type in (
        complaintcategory,
        urgencylevel,
        complaintstatus,
        routingteam,
        approvalstatus,
    ):
        enum_type.create(bind, checkfirst=True)

    # Remove string defaults before changing the column types; PostgreSQL
    # cannot automatically cast a VARCHAR default expression to an ENUM.
    op.execute("ALTER TABLE complaints ALTER COLUMN status DROP DEFAULT")
    op.execute("ALTER TABLE approvals ALTER COLUMN status DROP DEFAULT")

    op.alter_column(
        "complaints",
        "category",
        existing_type=sa.String(32),
        type_=complaintcategory,
        existing_nullable=True,
        postgresql_using="category::text::complaintcategory",
    )
    op.alter_column(
        "complaints",
        "urgency",
        existing_type=sa.String(16),
        type_=urgencylevel,
        existing_nullable=True,
        postgresql_using="urgency::text::urgencylevel",
    )
    op.alter_column(
        "complaints",
        "routing_team",
        existing_type=sa.String(16),
        type_=routingteam,
        existing_nullable=True,
        postgresql_using="routing_team::text::routingteam",
    )
    op.alter_column(
        "complaints",
        "status",
        existing_type=sa.String(24),
        type_=complaintstatus,
        existing_nullable=False,
        postgresql_using="status::text::complaintstatus",
    )
    op.alter_column(
        "approvals",
        "status",
        existing_type=sa.String(16),
        type_=approvalstatus,
        existing_nullable=False,
        postgresql_using="status::text::approvalstatus",
    )

    op.alter_column(
        "complaints",
        "status",
        server_default=sa.text("'pending'::complaintstatus"),
    )
    op.alter_column(
        "approvals",
        "status",
        server_default=sa.text("'pending'::approvalstatus"),
    )


def downgrade() -> None:
    op.execute("ALTER TABLE complaints ALTER COLUMN status DROP DEFAULT")
    op.execute("ALTER TABLE approvals ALTER COLUMN status DROP DEFAULT")

    op.alter_column(
        "complaints",
        "category",
        existing_type=complaintcategory,
        type_=sa.String(32),
        existing_nullable=True,
        postgresql_using="category::text",
    )
    op.alter_column(
        "complaints",
        "urgency",
        existing_type=urgencylevel,
        type_=sa.String(16),
        existing_nullable=True,
        postgresql_using="urgency::text",
    )
    op.alter_column(
        "complaints",
        "routing_team",
        existing_type=routingteam,
        type_=sa.String(16),
        existing_nullable=True,
        postgresql_using="routing_team::text",
    )
    op.alter_column(
        "complaints",
        "status",
        existing_type=complaintstatus,
        type_=sa.String(24),
        existing_nullable=False,
        postgresql_using="status::text",
        server_default="pending",
    )
    op.alter_column(
        "approvals",
        "status",
        existing_type=approvalstatus,
        type_=sa.String(16),
        existing_nullable=False,
        postgresql_using="status::text",
        server_default="pending",
    )

    bind = op.get_bind()
    for enum_type in (
        approvalstatus,
        routingteam,
        complaintstatus,
        urgencylevel,
        complaintcategory,
    ):
        enum_type.drop(bind, checkfirst=True)
