"""Auth + user schemas (matches contracts/openapi.yaml)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator


class UserOut(BaseModel):
    id: str
    email: str
    nickname: str | None
    role: Literal["admin", "user"]
    status: Literal["active", "banned"]
    preferred_locale: Literal["zh-CN", "en-US"]
    preferred_theme: Literal["light", "dark"]
    created_at: datetime


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    nickname: str | None = Field(default=None, max_length=64)

    @field_validator("password")
    @classmethod
    def password_strength(cls, value: str) -> str:
        has_letter = any(ch.isalpha() for ch in value)
        has_digit = any(ch.isdigit() for ch in value)
        if not (has_letter and has_digit):
            raise ValueError("password must contain at least one letter and one digit")
        return value

    @field_validator("nickname")
    @classmethod
    def nickname_clean(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1)


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    access_token_expires_in_seconds: int
    refresh_token_expires_in_seconds: int


class AuthResponse(TokenPair):
    user: UserOut
