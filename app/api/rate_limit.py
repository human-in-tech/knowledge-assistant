"""Persistent global query budget for the public demo profile."""

from datetime import UTC, date, datetime

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.storage.models import DailyDemoQueryUsage


def reserve_demo_query(session: Session, *, limit: int, usage_date: date | None = None) -> bool:
    """Atomically reserve one UTC-day query slot; count attempts before generation."""
    current_date = usage_date or datetime.now(UTC).date()
    usage = DailyDemoQueryUsage.__table__
    statement = (
        insert(usage)
        .values(usage_date=current_date, query_count=1)
        .on_conflict_do_update(
            index_elements=[usage.c.usage_date],
            set_={"query_count": usage.c.query_count + 1},
            where=usage.c.query_count < limit,
        )
        .returning(usage.c.query_count)
    )
    reserved_count = session.execute(statement).scalar_one_or_none()
    if reserved_count is None:
        session.rollback()
        return False
    session.commit()
    return True
