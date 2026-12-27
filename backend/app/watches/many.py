"""One action for many watches, all of it or nothing."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import AppError
from app.events import tell
from app.watches import service
from app.watches.models import Watch
from app.watches.schemas import ManyIn, ManyOut


async def do(db: AsyncSession, wanted: ManyIn, now: datetime) -> ManyOut:
    tag = (wanted.tag or "").strip()
    if wanted.action in ("add_tag", "remove_tag") and not tag:
        raise AppError(422, "tag_missing", "Enter a tag.")
    # Always in the same order, so that two actions at once can't each hold what the other one needs.
    # What was deleted meanwhile isn't there any more, which is no news to anyone.
    locked = select(Watch).where(Watch.id.in_(wanted.ids)).order_by(Watch.id).with_for_update()
    watches = (await db.scalars(locked)).all()
    logins = await service.logins(db, watches)
    result = ManyOut(done=0, left_out=[])
    for watch in sorted(watches, key=lambda watch: watch.name.casefold()):
        match wanted.action:
            case "pause":
                await service.pause(db, watch.id)
            case "resume":
                await service.resume(db, watch.id, now)
            case "delete":
                await service.delete(db, watch.id)
            case "check":
                login = watch.login_id and logins[watch.login_id]
                if watch.paused:
                    result.left_out.append(f"{watch.name} is paused.")
                    continue
                if login and login.state != "ready":
                    result.left_out.append(f"{watch.name} waits for you to sign in to {login.name}.")
                    continue
                # Not urgent: whoever is waiting for a page on the screen goes first.
                await service.check_now(db, watch.id, now, urgent=False)
            case "add_tag" | "remove_tag":
                await _change_tag(db, watch, tag, add=wanted.action == "add_tag")
        result.done += 1
    return result


async def _change_tag(db: AsyncSession, watch: Watch, tag: str, add: bool) -> None:
    others = [other for other in watch.tags if other.casefold() != tag.casefold()]
    had_it = len(others) < len(watch.tags)
    if had_it == add:
        return
    watch.tags = [*others, tag] if add else others
    await tell(db, "watch", watch.id)
