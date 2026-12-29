from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import AfterValidator, BaseModel

from app.account import service
from app.account.models import Account, SignIn
from app.db import Db
from app.errors import AppError

COOKIE = "megoo_session"

router = APIRouter(prefix="/account")


def _set_cookie(request: Request, response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE,
        token,
        max_age=int(service.SIGN_IN_LASTS.total_seconds()),
        httponly=True,
        samesite="lax",
        # Over plain http, as on a home network, a "secure" cookie would never come back.
        secure=request.url.scheme == "https",
    )


async def require_sign_in(request: Request, response: Response, db: Db) -> SignIn:
    now = request.app.state.clock()
    token = request.cookies.get(COOKIE)
    sign_in = await service.find_sign_in(db, token, now)
    due = sign_in is not None and now - sign_in.last_used_at >= service.RECORD_USE_EVERY
    if sign_in is None or (due and not await service.renew_sign_in(db, token, now)):
        raise AppError(401, "signed_out", "You're signed out. Sign in again.")
    if due:
        _set_cookie(request, response, token)
    return sign_in


async def require_account(db: Db, _: Annotated[SignIn, Depends(require_sign_in)]) -> Account:
    return await service.get_account(db)


CurrentSignIn = Annotated[SignIn, Depends(require_sign_in)]
CurrentAccount = Annotated[Account, Depends(require_account)]


def _address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


class Status(BaseModel):
    state: Literal["setup", "signed_out", "signed_in"]


class Setup(BaseModel):
    code: str
    password: str
    timezone: str


class Password(BaseModel):
    password: str


class PasswordChange(BaseModel):
    current: str
    new: str


class Preferences(BaseModel):
    timezone: str
    time_format: Literal["24h", "12h"]
    keep_pictures_days: Literal[30, 90, 365]
    push_on: bool
    telegram_on: bool
    app_address: str | None


class PreferencesChange(BaseModel):
    """Only what was sent is changed."""

    timezone: str = ""
    time_format: Literal["24h", "12h"] = "24h"
    keep_pictures_days: Literal[30, 90, 365] = 90
    push_on: bool = True
    telegram_on: bool = True
    app_address: Annotated[str | None, AfterValidator(service.usable_app_address)] = None


@router.get("/status")
async def status(request: Request, response: Response, db: Db) -> Status:
    if await service.get_account(db) is None:
        return Status(state="setup")
    now, token = request.app.state.clock(), request.cookies.get(COOKIE)
    sign_in = await service.find_sign_in(db, token, now)
    if sign_in is None or not await service.renew_sign_in(db, token, now):
        return Status(state="signed_out")
    # The app asks this each time it opens, which starts the 90 days again. The cookie is always
    # sent, because the frontend's server may have used the sign-in without the browser knowing.
    _set_cookie(request, response, token)
    return Status(state="signed_in")


@router.post("/setup", status_code=201)
async def set_up(body: Setup, request: Request, response: Response, db: Db) -> None:
    if await service.get_account(db) is not None:
        raise service.already_set_up()
    throttle, now = request.app.state.throttle, request.app.state.clock()
    await throttle.attempt(_address(request))
    service.check_setup_code(body.code, request.app.state.settings.secret_key)
    await throttle.succeeded(_address(request))
    await service.create_account(db, body.password, body.timezone, now)
    _set_cookie(request, response, await service.start_sign_in(db, now))


@router.post("/sign-in", status_code=204)
async def sign_in(body: Password, request: Request, response: Response, db: Db) -> None:
    await request.app.state.throttle.attempt(_address(request))
    await service.check_password(await service.get_account(db), body.password)
    await request.app.state.throttle.succeeded(_address(request))
    _set_cookie(request, response, await service.start_sign_in(db, request.app.state.clock()))


@router.post("/sign-out", status_code=204)
async def sign_out(request: Request, response: Response, db: Db) -> None:
    if token := request.cookies.get(COOKIE):
        await service.end_sign_in(db, token)
    response.delete_cookie(COOKIE)


@router.get("")
async def read(account: CurrentAccount) -> Preferences:
    return Preferences.model_validate(account, from_attributes=True)


@router.patch("")
async def update(body: PreferencesChange, account: CurrentAccount) -> Preferences:
    if "timezone" in body.model_fields_set:
        service.check_timezone(body.timezone)
    for name in body.model_fields_set:
        setattr(account, name, getattr(body, name))
    return Preferences.model_validate(account, from_attributes=True)


@router.post("/password", status_code=204)
async def change_password(
    body: PasswordChange, request: Request, account: CurrentAccount, current: CurrentSignIn, db: Db
) -> None:
    await request.app.state.throttle.attempt(_address(request))
    await service.check_password(account, body.current)
    await request.app.state.throttle.succeeded(_address(request))
    await service.change_password(db, account, body.new, keep=current)
