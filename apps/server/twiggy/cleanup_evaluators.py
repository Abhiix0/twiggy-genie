"""Review expired, unused fixture accounts before an operator deletes them."""

import argparse
import json
from datetime import timedelta

from sqlalchemy import delete, exists, select, tuple_
from sqlalchemy.orm import Session

from twiggy.config import Settings
from twiggy.db import create_database_engine
from twiggy.genie_models import Conversation
from twiggy.models import AccessToken, Cart, CartItem, User
from twiggy.order_models import CheckoutConfirmation, Order
from twiggy.quota_models import QuotaWindow
from twiggy.quotas import database_time


def cleanup(session: Session, *, apply: bool, limit: int = 500) -> dict[str, int | bool]:
    now = database_time(session)
    expired_before = now - timedelta(days=7)
    query = (
        select(User.id)
        .where(
            User.kind == "eval",
            User.created_at < expired_before,
            exists().where(AccessToken.user_id == User.id, AccessToken.purpose == "eval"),
            ~exists().where(
                AccessToken.user_id == User.id, AccessToken.expires_at >= expired_before
            ),
            ~exists().where(Conversation.user_id == User.id),
            ~exists().where(CheckoutConfirmation.user_id == User.id),
            ~exists().where(Order.user_id == User.id),
            ~exists().where(Cart.user_id == User.id, Cart.version != 1),
            ~exists().where(CartItem.cart_id == Cart.id, Cart.user_id == User.id),
        )
        .order_by(User.created_at, User.id)
        .limit(limit)
    )
    candidates = session.scalars(query.with_for_update(skip_locked=True) if apply else query).all()
    cutoff = int((now - timedelta(days=30)).timestamp())
    windows = (
        select(QuotaWindow.bucket, QuotaWindow.window_start)
        .where(QuotaWindow.window_start < cutoff)
        .order_by(QuotaWindow.window_start, QuotaWindow.bucket)
        .limit(limit)
    )
    stale_windows = session.execute(windows).all()
    if apply:
        session.execute(delete(User).where(User.id.in_(candidates)))
        session.execute(
            delete(QuotaWindow).where(
                tuple_(QuotaWindow.bucket, QuotaWindow.window_start).in_(
                    [(bucket, start) for bucket, start in stale_windows]
                )
            )
        )
    return {
        "dry_run": not apply,
        "unused_evaluators": len(candidates),
        "old_quota_windows": len(stale_windows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply", action="store_true", help="Delete the eligible rows after review"
    )
    parser.add_argument("--limit", type=int, default=500, help="Maximum rows of each kind (1–5000)")
    args = parser.parse_args()
    if not 1 <= args.limit <= 5000:
        parser.error("--limit must be between 1 and 5000")
    engine = create_database_engine(Settings())
    if engine is None:
        parser.error("DATABASE_URL is required")
    assert engine is not None
    try:
        with Session(engine) as session, session.begin():
            summary = cleanup(session, apply=args.apply, limit=args.limit)
        print(json.dumps(summary))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
