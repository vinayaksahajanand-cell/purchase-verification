"""The three operations. Every lookup is scoped to the supplied user_id."""

from sqlalchemy import exists, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import STATUS_UNVERIFIED, Autopay, AutopayAudit, Purchase
from app.schemas import AutopayRequest, PurchaseRequest


def _missing_purchase(session: Session, user_id: str) -> ApiError:
    """Why a (user_id, purchase_id) lookup found nothing."""
    if session.scalar(select(exists().where(Purchase.user_id == user_id))):
        return ApiError(409, "PURCHASE_ID_MISMATCH", "Purchase ID does not match.")
    return ApiError(404, "PURCHASE_RECORD_NOT_FOUND", "No existing purchase record found.")


def register_purchase(session: Session, data: PurchaseRequest) -> bool:
    """Save a purchase. Returns False if this exact record was already saved."""
    # The unique constraints decide, so two simultaneous requests cannot both win.
    inserted = session.scalar(
        insert(Purchase)
        .values(user_id=data.user_id, purchase_id=data.purchase_id, order_id=data.order_id)
        .on_conflict_do_nothing()
        .returning(Purchase.id)
    )
    if inserted is not None:
        session.commit()
        return True

    existing = session.scalar(select(Purchase).where(Purchase.purchase_id == data.purchase_id))
    if existing is None:
        raise ApiError(409, "DUPLICATE_ORDER_ID", "This Order ID is already registered.")
    if (existing.user_id, existing.order_id) != (data.user_id, data.order_id):
        # Say nothing about who owns it.
        raise ApiError(409, "DUPLICATE_PURCHASE_ID", "This Purchase ID is already registered.")
    return False


def verify_purchase(session: Session, user_id: str, purchase_id: str) -> str:
    """Return the Order ID of the user's purchase. Never writes."""
    # PostgreSQL itself rejects any write for the rest of this transaction.
    session.execute(text("SET TRANSACTION READ ONLY"))
    order_id = session.scalar(
        select(Purchase.order_id).where(
            Purchase.user_id == user_id, Purchase.purchase_id == purchase_id
        )
    )
    if order_id is None:
        raise _missing_purchase(session, user_id)
    return order_id


def associate_autopay(session: Session, data: AutopayRequest) -> tuple[str, str]:
    """Save or replace a purchase's Autopay ID.

    Returns (outcome, status), outcome being "created", "updated" or "unchanged".
    """
    # Locking the purchase row makes concurrent updates to it take turns.
    purchase = session.scalar(
        select(Purchase)
        .where(Purchase.user_id == data.user_id, Purchase.purchase_id == data.purchase_id)
        .with_for_update()
    )
    if purchase is None:
        raise _missing_purchase(session, data.user_id)
    if purchase.order_id != data.order_id:
        raise ApiError(409, "ORDER_ID_MISMATCH", "Order ID does not match this purchase.")

    autopay = session.scalar(select(Autopay).where(Autopay.purchase_id == data.purchase_id))
    if autopay is not None and autopay.autopay_id == data.autopay_id:
        return "unchanged", autopay.status

    # Writers of the same Autopay ID take turns too. Without this, two users claiming
    # it at once could deadlock on the exclusion constraint instead of one getting 409.
    session.execute(
        select(func.pg_advisory_xact_lock(func.hashtextextended(data.autopay_id, 0)))
    )

    if autopay is None:
        outcome, old_autopay_id = "created", None
        autopay = Autopay(
            user_id=data.user_id,
            purchase_id=data.purchase_id,
            order_id=data.order_id,
        )
        session.add(autopay)
    else:
        outcome, old_autopay_id = "updated", autopay.autopay_id

    autopay.autopay_id = data.autopay_id
    # A new ID has not been confirmed by any payment provider.
    autopay.status = STATUS_UNVERIFIED

    try:
        session.flush()
    except IntegrityError as exc:
        if exc.orig.diag.constraint_name != "ex_autopay_id_single_user":
            raise
        raise ApiError(409, "AUTOPAY_ID_IN_USE", "This Autopay ID cannot be used.") from None

    session.add(
        AutopayAudit(
            autopay_ref=autopay.id,
            old_autopay_id=old_autopay_id,
            new_autopay_id=data.autopay_id,
        )
    )
    session.commit()
    return outcome, STATUS_UNVERIFIED
