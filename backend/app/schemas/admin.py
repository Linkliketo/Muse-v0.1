"""Admin model management schemas (contract v0.2.0)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.passes import QuotaConfigIn


class AdminModelPatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str | None = Field(default=None, max_length=500)
    status: Literal[
        "draft", "internal", "canary", "trial", "released", "maintenance", "archived"
    ] | None = None
    access_type: Literal["free", "pass_required"] | None = None
    is_guest_allowed: bool | None = None
    is_download_allowed: bool | None = None
    is_mock: bool | None = None
    engine_config: dict[str, Any] | None = None
    free_guest_quota: QuotaConfigIn | None = None
    free_user_quota: QuotaConfigIn | None = None
    default_quota_config: QuotaConfigIn | None = None

    def update_fields(self) -> dict[str, Any]:
        data = self.model_dump(exclude_unset=True)
        data.pop("reason", None)
        return data
