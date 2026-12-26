from uuid import UUID

from fastapi import APIRouter
from fastapi.responses import FileResponse

from app.errors import AppError
from app.pictures import store

router = APIRouter()


@router.get("/pictures/{id}")
async def read(id: UUID) -> FileResponse:
    file = store.path(id)
    if not file.is_file():
        raise AppError(404, "not_found", "This picture doesn't exist any more.")
    # Pages can be private, so nothing between here and the user may keep it.
    return FileResponse(file, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})
