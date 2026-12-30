import json
import logging
import re
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from uuid import UUID, uuid4

from fastapi import Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pwdlib.exceptions import UnknownHashError
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection
from sqlalchemy.exc import SQLAlchemyError

from app.auth.authorization import (
    Permission,
    Principal,
)
from app.auth.security import Busy, origin
from app.auth.service import AuthService, Denied

API_PREFIX = "/api/v1/"
PREFIX = "/api/v1/auth"
logger = logging.getLogger("uvicorn.error")
COOKIE_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: UUID
    field_errors: dict[str, list[str]] = Field(default_factory=dict)


MESSAGES = {
    "PASSWORD_CHANGE_REQUIRED": "本人パスワード変更後に再ログインしてください。",
    "EMAIL_EXISTS": "このメールアドレスは登録済みです。",
    "EDIT_TOKEN_CONFLICT": "変更されています。再取得してください。",
    "AUTH_VERSION_LIMIT": "認証版の上限です。管理者に保守を依頼してください。",
    "ACTIVE_LOANS": "貸出中のため無効化できません。",
    "LAST_ADMIN": "通常利用可能な管理者が必要です。",
    "ASSET_CODE_EXISTS": "この管理番号は登録済みです。",
    "ASSET_VERSION_LIMIT": "更新可能な版の上限に達しました。",
    "ASSET_VERSION_CONFLICT": "変更されています。再取得してください。",
    "FORBIDDEN": "この操作を実行する権限がありません。",
    "NOT_FOUND": "対象が見つかりません。",
    "CONFLICT": "現在の状態では操作できません。",
    "SERVICE_UNAVAILABLE": "時間をおいて再試行してください。",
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


def error_response(request, error: Denied, fields=None):
    headers = {"Cache-Control": "no-store", "X-Request-ID": str(request.state.request_id)}
    if error.retry is not None:
        headers["Retry-After"] = str(error.retry)
    return JSONResponse(
        ErrorBody(
            code=error.code,
            message=MESSAGES[error.code],
            request_id=request.state.request_id,
            field_errors=fields or {},
        ).model_dump(mode="json", exclude_defaults=True),
        status_code=error.status,
        headers=headers,
    )


async def api_boundary(request: Request, call_next):
    if not request.url.path.startswith(API_PREFIX):
        return await call_next(request)
    request.state.request_id = uuid4()
    started = time.monotonic()
    try:
        response = await call_next(request)
    except Denied as error:
        response = error_response(request, error)
    except SQLAlchemyError, Busy, UnknownHashError:
        code = (
            "AUTH_UNAVAILABLE"
            if request.url.path.startswith(PREFIX + "/")
            else "SERVICE_UNAVAILABLE"
        )
        response = error_response(request, Denied(503, code))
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
                "event": "auth_request"
                if request.url.path.startswith(PREFIX + "/")
                else "api_request",
                "request_id": str(request.state.request_id),
                "method": request.method
                if request.method in {"GET", "POST", "PATCH", "PUT", "DELETE"}
                else "OTHER",
                "route": getattr(route, "path", API_PREFIX),
                "status": response.status_code,
                "elapsed_ms": round((time.monotonic() - started) * 1000, 3),
            }
        ),
    )


class LimitJsonBody:
    def __init__(self, app, *, business_limit: int = 65536):
        self.business_limit = business_limit
        self.app = app

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] != "http"
            or scope["method"] not in {"POST", "PATCH", "PUT", "DELETE"}
            or not scope["path"].startswith(API_PREFIX)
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
        limit = 8192 if scope["path"].startswith(PREFIX + "/") else self.business_limit
        body = bytearray()
        more = True
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(chunk) > limit - len(body):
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

    if request.url.path.startswith(API_PREFIX):
        fields = {}
        if (
            request.url.path.startswith(("/api/v1/assets", "/api/v1/users"))
            or request.url.path in {"/api/v1/loans", "/api/v1/borrowers"}
        ) and isinstance(error, RequestValidationError):
            for item in error.errors():
                loc = item["loc"]
                if len(loc) >= 2 and loc[1] in {
                    "asset_code",
                    "borrower_id",
                    "name",
                    "category",
                    "manufacturer",
                    "model",
                    "serial_number",
                    "notes",
                    "version",
                    "page",
                    "page_size",
                    "status",
                    "q",
                    "id",
                }:
                    fields[loc[1]] = [
                        "入力が必要です。"
                        if item["type"] == "missing"
                        else "入力内容を確認してください。"
                    ]
        return error_response(request, Denied(422, "VALIDATION_ERROR"), fields)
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


@contextmanager
def authorized_read(
    request: Request, permission: Permission
) -> Iterator[tuple[Connection, Principal]]:
    service = get_service(request)
    with service.authorized_read(cookie_token(request, service), permission) as operation:
        yield operation


@contextmanager
def authorized_write(
    request: Request,
    permission: Permission,
    *,
    owner_under_lock: Callable[[Connection], UUID] | None = None,
) -> Iterator[tuple[Connection, Principal]]:
    """Single-user writes only. Resolve persisted ownership on the transaction connection."""
    service = get_service(request)
    check_origin(request, service)
    with service.authorized_write(
        cookie_token(request, service),
        csrf_header(request),
        permission,
        owner_under_lock=owner_under_lock,
    ) as operation:
        yield operation
