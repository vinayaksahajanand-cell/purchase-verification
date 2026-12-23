"""purchases, autopay and autopay_audit tables

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ExcludeConstraint

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def _id_column(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.String(128), nullable=nullable)


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def upgrade() -> None:
    # Needed for the "one user per Autopay ID" constraint.
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")

    op.create_table(
        "purchases",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        _id_column("user_id"),
        _id_column("purchase_id"),
        _id_column("order_id"),
        _timestamp("created_at"),
        sa.UniqueConstraint("purchase_id", name="uq_purchases_purchase_id"),
        sa.UniqueConstraint("order_id", name="uq_purchases_order_id"),
        sa.UniqueConstraint(
            "user_id", "purchase_id", "order_id", name="uq_purchases_user_purchase_order"
        ),
    )

    op.create_table(
        "autopay",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        _id_column("user_id"),
        _id_column("purchase_id"),
        _id_column("order_id"),
        _id_column("autopay_id"),
        sa.Column("status", sa.String(16), nullable=False, server_default="unverified"),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.ForeignKeyConstraint(
            ["user_id", "purchase_id", "order_id"],
            ["purchases.user_id", "purchases.purchase_id", "purchases.order_id"],
            name="fk_autopay_purchase",
        ),
        sa.UniqueConstraint("purchase_id", name="uq_autopay_purchase_id"),
        ExcludeConstraint(
            ("autopay_id", "="),
            ("user_id", "<>"),
            name="ex_autopay_id_single_user",
            using="gist",
        ),
        sa.CheckConstraint("status IN ('unverified', 'verified')", name="ck_autopay_status"),
    )

    op.create_table(
        "autopay_audit",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("autopay_ref", sa.BigInteger, nullable=False),
        _id_column("old_autopay_id", nullable=True),
        _id_column("new_autopay_id"),
        _timestamp("changed_at"),
        sa.ForeignKeyConstraint(["autopay_ref"], ["autopay.id"], name="fk_autopay_audit_autopay"),
    )
    op.create_index("ix_autopay_audit_autopay_ref", "autopay_audit", ["autopay_ref"])


def downgrade() -> None:
    op.drop_table("autopay_audit")
    op.drop_table("autopay")
    op.drop_table("purchases")
