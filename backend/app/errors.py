"""Every error the API gives looks the same: {"detail": {"code": …, "message": …}}."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException


class AppError(Exception):
    """An error to show. `message` is written for the user and shown as it is."""

    def __init__(self, status: int, code: str, message: str, headers: dict[str, str] | None = None):
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.headers = headers


def _answer(status: int, code: str, message: str, headers=None) -> JSONResponse:
    return JSONResponse({"detail": {"code": code, "message": message}}, status, headers)


def add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def app_error(_: Request, error: AppError):
        return _answer(error.status, error.code, error.message, error.headers)

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, error: HTTPException):
        if error.status_code == 404:
            return _answer(404, "not_found", "There's nothing at this address.")
        return _answer(error.status_code, "refused", "That isn't possible here.", error.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(_: Request, error: RequestValidationError):
        # Never repeats what was sent, because it may be a password.
        return _answer(422, "invalid_input", "Something in the form is missing or not valid.")

    @app.exception_handler(Exception)
    async def unexpected(_: Request, error: Exception):
        return _answer(500, "server_error", "Something went wrong on the server. Try again.")
