import re
from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, Field, model_validator
from pydantic.json_schema import SkipJsonSchema

from app.api.common import Input

MAX_VERSION = 9007199254740991
Version = Annotated[int, Field(strict=True, ge=1, le=MAX_VERSION)]
Status = Literal["AVAILABLE", "ON_LOAN", "MAINTENANCE", "RETIRED"]


def checked(value: object) -> str:
    if not isinstance(value, str) or "\0" in value or re.search(r"[\ud800-\udfff]", value):
        raise ValueError
    return value


def trimmed(value: object) -> str:
    return checked(value).strip()


def optional(value: object) -> str | None:
    return None if value is None else trimmed(value) or None


def normalize_notes(value: object) -> str | None:
    if value is None:
        return None
    normalized = checked(value).replace("\r\n", "\n").replace("\r", "\n")
    return normalized if normalized.strip() else None


def code(value: object) -> str:
    raw = trimmed(value)
    if not re.fullmatch("[A-Za-z0-9_-]{1,40}", raw):
        raise ValueError
    return raw.upper()


Name = Annotated[str, Field(min_length=1, max_length=120), BeforeValidator(trimmed)]
Category = Annotated[str, Field(min_length=1, max_length=80), BeforeValidator(trimmed)]
OptionalText = Annotated[Annotated[str, Field(max_length=120)] | None, BeforeValidator(optional)]


class OptionalFields(Input):
    manufacturer: OptionalText = None
    model: OptionalText = None
    serial_number: OptionalText = None
    notes: Annotated[
        Annotated[str, Field(max_length=2000)] | None, BeforeValidator(normalize_notes)
    ] = None


class AssetCreate(OptionalFields):
    asset_code: Annotated[str, Field(min_length=1, max_length=40), BeforeValidator(code)]
    name: Name
    category: Category


class AssetPatch(OptionalFields):
    model_config = {"json_schema_extra": {"minProperties": 2}}
    version: Version
    name: Annotated[Name | SkipJsonSchema[None], BeforeValidator(trimmed)] = Field(
        default_factory=lambda: None
    )
    category: Annotated[Category | SkipJsonSchema[None], BeforeValidator(trimmed)] = Field(
        default_factory=lambda: None
    )

    @model_validator(mode="after")
    def has_edit(self) -> Self:
        if not self.model_fields_set - {"version"}:
            raise ValueError
        return self


class AssetFilter(Input):
    q: OptionalText = None
    category: Annotated[Annotated[str, Field(max_length=80)] | None, BeforeValidator(optional)] = (
        None
    )
    status: Status | None = None


def decimal(value: object) -> int:
    if isinstance(value, str) and re.fullmatch("[0-9]+", value):
        return int(value)
    if type(value) is int:
        return value
    raise ValueError


class AssetQuery(AssetFilter):
    page: Annotated[int, Field(ge=1, le=2147483647), BeforeValidator(decimal)] = 1
    page_size: Annotated[int, Field(ge=1, le=100), BeforeValidator(decimal)] = 20


class AssetListItem(BaseModel):
    id: UUID
    asset_code: str
    name: str
    category: str
    status: Status
    updated_at: datetime


class AssetResponse(AssetListItem):
    created_at: datetime
    version: Version
    manufacturer: str | None
    model: str | None
    serial_number: str | None
    notes: str | None


class AssetPage(BaseModel):
    items: list[AssetListItem]
    total: int
    page: int
    page_size: int


class StateInput(Input):
    version: Version


class CheckoutInput(StateInput):
    borrower_id: Annotated[UUID, Field(strict=False)] | SkipJsonSchema[None] = Field(
        default_factory=lambda: None
    )

    @model_validator(mode="after")
    def nonnull(self) -> Self:
        if "borrower_id" in self.model_fields_set and self.borrower_id is None:
            raise ValueError
        return self


class StateResult(BaseModel):
    id: UUID
    status: Status
    version: Version
    updated_at: datetime


class Borrower(BaseModel):
    id: UUID
    display_name: str


class AdminLoan(BaseModel):
    borrower: Borrower
    checked_out_at: datetime


class MemberLoan(BaseModel):
    is_mine: bool


class AssetDetail(AssetResponse):
    current_loan: AdminLoan | MemberLoan | None


class HistoryAsset(BaseModel):
    id: UUID
    asset_code: str
    name: str


class HistoryItem(BaseModel):
    id: UUID
    asset: HistoryAsset
    checked_out_at: datetime
    returned_at: datetime | None


class AdminHistory(HistoryItem):
    borrower: Borrower


class MemberHistory(HistoryItem):
    borrower: Literal["SELF"]


class PageQuery(Input):
    page: Annotated[int, Field(ge=1, le=2147483647), BeforeValidator(decimal)] = 1
    page_size: Annotated[int, Field(ge=1, le=100), BeforeValidator(decimal)] = 20


class BorrowerQuery(PageQuery):
    q: Category | SkipJsonSchema[None] = Field(default_factory=lambda: None)


class Page[T](BaseModel):
    items: list[T]
    total: int = Field(ge=0)
    page: int = Field(ge=1, le=2147483647)
    page_size: int = Field(ge=1, le=100)
