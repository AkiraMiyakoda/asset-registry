import json
import logging
import re
import time
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pwdlib.exceptions import UnknownHashError
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError

from app.auth.security import Busy, normalize_email, origin, peer_key
from app.auth.service import AuthService, Denied

PREFIX = "/api/v1/auth"
logger = logging.getLogger("uvicorn.error")
router = APIRouter(prefix=PREFIX)


def unicode_password(value: str) -> str:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("Invalid password encoding") from None
    return value


Password = Annotated[
    str, Field(min_length=12, max_length=128, json_schema_extra={"writeOnly": True})
]
COOKIE_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Login(Input):
    email: str = Field(min_length=1, max_length=1024)
    password: Password


class ChangePassword(Input):
    current_password: Password
    new_password: Password


class User(BaseModel):
    id: UUID
    email: str
    display_name: str
    role: Literal["ADMIN", "MEMBER"]
    is_active: Literal[True]


class Identity(BaseModel):
    user: User
    expires_at: datetime


class Csrf(BaseModel):
    csrf_token: str


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: UUID


MESSAGES = {
    "INVALID_CREDENTIALS": "メールアドレスまたはパスワードが正しくありません。",
    "UNAUTHENTICATED": "ログインしてください。",
    "ALREADY_AUTHENTICATED": "すでにログインしています。",
    "RATE_LIMITED": "時間をおいて再試行してください。",
    "CURRENT_PASSWORD_INVALID": "現在のパスワードを確認してください。",
    "PASSWORD_UNCHANGED": "異なるパスワードを指定してください。",
    "ORIGIN_REJECTED": "リクエストを受け付けられません。",
    "CSRF_INVALID": "画面を再読み込みして再試行してください。",
    "VALIDATION_ERROR": "入力を確認してください。",
    "UNSUPPORTED_MEDIA_TYPE": "JSONを送信してください。",
    "AUTH_UNAVAILABLE": "時間をおいて再試行してください。",
    "INTERNAL_ERROR": "処理中に問題が発生しました。",
}


def error_response(request, error: Denied):
    headers = {"Cache-Control": "no-store", "X-Request-ID": str(request.state.request_id)}
    if error.retry is not None:
        headers["Retry-After"] = str(error.retry)
    return JSONResponse(
        ErrorBody(
            code=error.code, message=MESSAGES[error.code], request_id=request.state.request_id
        ).model_dump(mode="json"),
        status_code=error.status,
        headers=headers,
    )


async def auth_boundary(request: Request, call_next):
    if not request.url.path.startswith(PREFIX + "/"):
        return await call_next(request)
    request.state.request_id = uuid4()
    started = time.monotonic()
    try:
        response = await call_next(request)
    except Denied as error:
        response = error_response(request, error)
    except SQLAlchemyError, Busy, UnknownHashError:
        response = error_response(request, Denied(503, "AUTH_UNAVAILABLE"))
    except Exception:
        response = error_response(request, Denied(500, "INTERNAL_ERROR"))
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Request-ID"] = str(request.state.request_id)
    log_request(request, response, started)
    return response


def log_request(request: Request, response: Response, started: float) -> None:
    route = request.scope.get("route")
    logger.info(
        "%s",
        json.dumps(
            {
                "event": "auth_request",
                "request_id": str(request.state.request_id),
                "method": request.method if request.method in {"GET", "POST"} else "OTHER",
                "route": getattr(route, "path", PREFIX),
                "status": response.status_code,
                "elapsed_ms": round((time.monotonic() - started) * 1000, 3),
            }
        ),
    )


class LimitAuthBody:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or not scope["path"].startswith(PREFIX + "/")
        ):
            await self.app(scope, receive, send)
            return
        started = time.monotonic()
        request = Request(scope)

        async def reject(code: int, reason: str) -> None:
            request.state.request_id = uuid4()
            response = error_response(request, Denied(code, reason))
            log_request(request, response, started)
            await response(scope, receive, send)

        types = request.headers.getlist("content-type")
        if len(types) != 1 or types[0].partition(";")[0].strip().lower() != "application/json":
            await reject(415, "UNSUPPORTED_MEDIA_TYPE")
            return
        body = bytearray()
        more = True
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(chunk) > 8192 - len(body):
                await reject(422, "VALIDATION_ERROR")
                return
            body.extend(chunk)
            more = message.get("more_body", False)

        try:
            json.loads(body.decode("utf-8"))
        except ValueError, RecursionError:
            await reject(422, "VALIDATION_ERROR")
            return
        except Exception:
            await reject(500, "INTERNAL_ERROR")
            return

        async def replay():
            nonlocal more
            if more:
                return await receive()
            more = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)


async def validation_error(request: Request, error: Exception):
    from fastapi.exception_handlers import request_validation_exception_handler

    if request.url.path.startswith(PREFIX + "/"):
        return error_response(request, Denied(422, "VALIDATION_ERROR"))
    assert isinstance(error, RequestValidationError)
    return await request_validation_exception_handler(request, error)


def get_service(request: Request) -> AuthService:
    service: AuthService | None = request.app.state.auth
    if service is None:
        raise Denied(503, "AUTH_UNAVAILABLE")
    return service


def check_origin(request: Request, service: AuthService, *, required=True) -> None:
    origins = request.headers.getlist("origin")
    refs = request.headers.getlist("referer")
    try:
        if len(origins) > 1 or len(refs) > 1:
            raise ValueError
        values = [origin(value) for value in origins] + [
            origin(value, referer=True) for value in refs
        ]
        if (required and not values) or any(
            value != service.config.allowed_origin for value in values
        ):
            raise ValueError
        if request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}:
            raise ValueError
    except ValueError:
        raise Denied(403, "ORIGIN_REJECTED") from None


def cookie_token(request: Request, service: AuthService) -> str | None:
    pairs = [
        value
        for header in request.headers.getlist("cookie")
        for part in header.split(";")
        for name, _, value in [part.strip().partition("=")]
        if name == service.config.cookie
    ]
    return pairs[0] if len(pairs) == 1 and COOKIE_PATTERN.fullmatch(pairs[0]) else None


def csrf_header(request: Request) -> str | None:
    values = request.headers.getlist("x-csrf-token")
    return values[0] if len(values) == 1 and COOKIE_PATTERN.fullmatch(values[0]) else None


def source(request: Request) -> bytes:
    try:
        return peer_key(request.client.host if request.client else "")
    except ValueError:
        raise Denied(403, "ORIGIN_REJECTED") from None


def public_identity(row, expires) -> Identity:
    return Identity(user=User.model_validate(dict(row)), expires_at=expires)


def cookie(response: Response, service: AuthService, secret: str = ""):
    if secret:
        response.set_cookie(
            service.config.cookie,
            secret,
            max_age=43_200,
            secure=service.config.secure,
            httponly=True,
        )
    else:
        response.delete_cookie(service.config.cookie, secure=service.config.secure, httponly=True)


def responses(*codes: int):
    return {
        code: {
            "model": ErrorBody,
            **(
                {"headers": {"Retry-After": {"schema": {"type": "integer"}}}} if code == 429 else {}
            ),
        }
        for code in (*codes, 500, 503)
    }


COOKIE_SECURITY: list[dict[str, list[str]]] = [{"SessionCookie": []}]
WRITE_SECURITY: list[dict[str, list[str]]] = [{"SessionCookie": [], "CsrfHeader": []}]


@router.post("/login", operation_id="login", responses=responses(401, 403, 409, 415, 422, 429))
def login(body: Login, request: Request, response: Response) -> Identity:
    service = get_service(request)
    check_origin(request, service)
    try:
        email = normalize_email(body.email)
    except ValueError:
        raise Denied(422, "VALIDATION_ERROR") from None
    user, expiry, secret = service.login(
        email,
        body.password,
        source(request),
        request.state.request_id,
        cookie_token(request, service),
    )
    cookie(response, service, secret)
    return public_identity(user, expiry)


@router.get(
    "/me",
    operation_id="getCurrentUser",
    responses=responses(401),
    openapi_extra={"security": COOKIE_SECURITY},
)
def me(request: Request) -> Identity:
    service = get_service(request)
    with service.engine.connect() as connection:
        user = service.require(connection, cookie_token(request, service))
        return public_identity(user, user["expires_at"])


@router.get(
    "/csrf",
    operation_id="getCsrfToken",
    responses=responses(401, 403),
    openapi_extra={"security": COOKIE_SECURITY},
)
def csrf(request: Request) -> Csrf:
    service = get_service(request)
    check_origin(request, service, required=False)
    with service.engine.connect() as connection:
        user = service.require(connection, cookie_token(request, service))
        return Csrf(csrf_token=service.config.csrf(user["session_id"].bytes))


@router.post(
    "/logout",
    operation_id="logout",
    status_code=204,
    responses=responses(401, 403, 415, 422),
    openapi_extra={"security": WRITE_SECURITY},
)
def logout(body: Input, request: Request) -> Response:
    service = get_service(request)
    check_origin(request, service)
    service.logout(cookie_token(request, service), csrf_header(request), request.state.request_id)
    response = Response(status_code=204)
    cookie(response, service)
    return response


@router.post(
    "/change-password",
    operation_id="changePassword",
    status_code=204,
    responses=responses(401, 403, 415, 422, 429),
    openapi_extra={"security": WRITE_SECURITY},
)
def change_password(body: ChangePassword, request: Request) -> Response:
    service = get_service(request)
    check_origin(request, service)
    service.change_password(
        cookie_token(request, service),
        csrf_header(request),
        body.current_password,
        body.new_password,
        source(request),
        request.state.request_id,
    )
    response = Response(status_code=204)
    cookie(response, service)
    return response
