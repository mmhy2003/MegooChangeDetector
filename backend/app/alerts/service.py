"""When to alert. Called in the transaction that saves the reason for it."""

from collections.abc import Collection, Mapping
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.account.service import get_account
from app.alerts.channel import Channels
from app.alerts.models import Alert, Delivery
from app.changes.models import Change
from app.checks.problems import explain
from app.jobs import queue
from app.watches.models import Watch

SERIOUS = 3  # failed checks in a row

DeliveryState = Literal["none", "waiting", "sent", "failed"]


async def alert_about_change(
    db: AsyncSession, watch: Watch, change: Change, now: datetime, channels: Channels
) -> None:
    alert = Alert(kind="change", change_id=change.id, body=change.description, path=f"/changes/{change.id}")
    alert.watch_id, alert.title, alert.created_at = watch.id, watch.name, now
    db.add(alert)
    await db.flush()
    await _send_out(db, watch, alert.id, now, channels)


async def alert_about_problem(db: AsyncSession, watch: Watch, now: datetime, channels: Channels) -> None:
    """Call after each failed check. It alerts once the problem is serious, and then not again."""
    if watch.problem is None or watch.failures < SERIOUS:
        return
    title, advice = explain(watch.problem, watch.problem_detail)
    alert = insert(Alert).values(
        id=uuid4(),
        kind="problem",
        watch_id=watch.id,
        problem_since=watch.problem_since,
        title=watch.name,
        body=f"{title}. {advice}",
        path=f"/watches/{watch.id}",
        created_at=now,
    )
    new = await db.scalar(
        alert.on_conflict_do_nothing(constraint="alert_once_per_problem").returning(Alert.id)
    )
    if new:
        await _send_out(db, watch, new, now, channels)


async def _send_out(db: AsyncSession, watch: Watch, alert: UUID, now: datetime, channels: Channels) -> None:
    account = await get_account(db)
    if account is None:
        return
    for name, channel in channels.items():
        # The watch's own choice, or else what's in Settings.
        choice = getattr(watch, name)
        wanted = getattr(account, f"{name}_on") if choice is None else choice
        if wanted and await channel.is_ready(db):
            delivery = Delivery(id=uuid4(), alert_id=alert, channel=name)
            db.add(delivery)
            await queue.put(db, "deliver", delivery.id, now)


async def delivery_states(db: AsyncSession, changes: Collection[UUID]) -> Mapping[UUID, DeliveryState]:
    """How it went for each of these changes. One channel that worked is enough."""
    query = select(Alert.change_id, Delivery.state).join(Delivery.alert).where(Alert.change_id.in_(changes))
    states: dict[UUID, set[str]] = {}
    for change, state in await db.execute(query):
        states.setdefault(change, set()).add(state)
    best: tuple[DeliveryState, ...] = ("sent", "waiting", "failed")
    return {change: next(s for s in best if s in found) for change, found in states.items()}
