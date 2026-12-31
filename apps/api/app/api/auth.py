from datetime import datetime
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from app.api.common import (
    COOKIE_SECURITY,
    PREFIX,
    WRITE_SECURITY,
    Input,
    check_origin,
    cookie_token,
    csrf_header,
    get_service,
    responses,
)
from app.auth.security import normalize_email, peer_key
from app.auth.service import AuthService, Denied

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
    must_change_password: bool = Field(
        description="True restricts this session to identity, CSRF, password change and logout.",
        json_schema_extra={"readOnly": True},
    )
    user: User
    expires_at: datetime
    session_epoch: str = Field(pattern="^[0-9a-f]{64}$", json_schema_extra={"readOnly": True})


class Csrf(BaseModel):
    csrf_token: str


def source(request: Request) -> bytes:
    try:
        return peer_key(request.client.host if request.client else "")
    except ValueError:
        raise Denied(403, "ORIGIN_REJECTED") from None


def public_identity(row, expires) -> Identity:
    epoch = sha256(b"asset-registry/session-epoch/v1\x00" + row["session_id"].bytes).hexdigest()
    return Identity(
        must_change_password=row["must_change_password"],
        user=User.model_validate(dict(row)),
        expires_at=expires,
        session_epoch=epoch,
    )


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


change_errors = responses(401, 403, 409, 415, 422, 429)
change_errors[409]["description"] = "AUTH_VERSION_LIMIT"


@router.post(
    "/change-password",
    operation_id="changePassword",
    status_code=204,
    responses=change_errors,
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
