"""Admin routes for the maintenance inbox. Mounted by ``create_app``, which
supplies the registry and signed-in-administrator dependencies (writes also
need the session's CSRF token).

The inbox is read from the registry as the worker last reconciled it; a
disposition takes effect at once. Inbox data is server-only and never goes
into the public export."""

from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from spark.maintenance import inbox
from spark.registry import Registry


class DispositionIn(BaseModel):
    finding_key: str = Field(max_length=300)
    disposition: str = Field(max_length=40)
    note: str = Field(default="", max_length=inbox.NOTE_LIMIT)
    review_on: Optional[str] = Field(default=None, max_length=10)


def build_inbox_router(admin: Any, get_registry: Callable[..., Any]) -> APIRouter:
    router = APIRouter()
    registry_dep = Depends(get_registry)

    @router.get("/api/inbox")
    def read_inbox(session=admin, registry: Registry = registry_dep) -> Dict[str, Any]:
        return inbox.build_inbox(registry)

    @router.post("/api/dispositions", status_code=201)
    def add_disposition(
        body: DispositionIn, session=admin, registry: Registry = registry_dep
    ) -> Dict[str, Any]:
        try:
            return inbox.record_disposition(
                registry,
                finding_key=body.finding_key,
                disposition=body.disposition,
                note=body.note,
                review_on=body.review_on,
                decided_by=session["username"],
            )
        except inbox.DispositionError as error:
            raise HTTPException(
                422, {"code": "invalid", "message": str(error)}
            ) from error

    return router
