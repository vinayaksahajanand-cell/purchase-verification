from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

ID_LENGTH = 128
STATUS_UNVERIFIED = "unverified"
STATUS_VERIFIED = "verified"


class Base(DeclarativeBase):
    pass


class Purchase(Base):
    """One row per purchase. Rows are only ever added, so history is kept."""

    __tablename__ = "purchases"
    __table_args__ = (
        UniqueConstraint("purchase_id", name="uq_purchases_purchase_id"),
        UniqueConstraint("order_id", name="uq_purchases_order_id"),
        # Target of the autopay foreign key; also serves lookups by user_id.
        UniqueConstraint(
            "user_id", "purchase_id", "order_id", name="uq_purchases_user_purchase_order"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(ID_LENGTH))
    purchase_id: Mapped[str] = mapped_column(String(ID_LENGTH))
    order_id: Mapped[str] = mapped_column(String(ID_LENGTH))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Autopay(Base):
    """The current Autopay ID of one purchase."""

    __tablename__ = "autopay"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "purchase_id", "order_id"],
            ["purchases.user_id", "purchases.purchase_id", "purchases.order_id"],
            name="fk_autopay_purchase",
        ),
        UniqueConstraint("purchase_id", name="uq_autopay_purchase_id"),
        # One Autopay ID may cover several purchases, but only of the same user.
        ExcludeConstraint(
            ("autopay_id", "="),
            ("user_id", "<>"),
            name="ex_autopay_id_single_user",
            using="gist",
        ),
        CheckConstraint("status IN ('unverified', 'verified')", name="ck_autopay_status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(ID_LENGTH))
    purchase_id: Mapped[str] = mapped_column(String(ID_LENGTH))
    order_id: Mapped[str] = mapped_column(String(ID_LENGTH))
    autopay_id: Mapped[str] = mapped_column(String(ID_LENGTH))
    status: Mapped[str] = mapped_column(String(16), server_default=STATUS_UNVERIFIED)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class AutopayAudit(Base):
    """Append-only history of Autopay ID changes."""

    __tablename__ = "autopay_audit"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    autopay_ref: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("autopay.id", name="fk_autopay_audit_autopay"), index=True
    )
    old_autopay_id: Mapped[str | None] = mapped_column(String(ID_LENGTH))
    new_autopay_id: Mapped[str] = mapped_column(String(ID_LENGTH))
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
