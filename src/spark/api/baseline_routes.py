"""Admin routes for each repository's functional baseline. Mounted by
``create_app``, which supplies the registry and signed-in-administrator
dependencies (writes also need the session's CSRF token)."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from spark.api.catalog_routes import http_error
from spark.maintenance import baseline
from spark.registry import Registry
from spark.registry.store import RegistryError


class BaselineIn(BaseModel):
    full_name: str = Field(max_length=200)
    kind: Optional[str] = Field(default=None, max_length=40)
    core_function: str = Field(default="", max_length=baseline.MAX_TEXT)
    validation_approach: str = Field(default="", max_length=baseline.MAX_TEXT)
    not_applicable: bool = False
    job_kinds: Dict[str, List[str]] = Field(default_factory=dict)


def build_baseline_router(admin: Any, get_registry: Callable[..., Any]) -> APIRouter:
    router = APIRouter()
    registry_dep = Depends(get_registry)

    @router.get("/api/baselines")
    def list_baselines(
        session=admin, registry: Registry = registry_dep
    ) -> Dict[str, Any]:
        return {
            "repository_kinds": list(baseline.REPOSITORY_KINDS),
            "job_kinds": list(baseline.JOB_KINDS),
            "baselines": baseline.baselines(registry),
        }

    @router.put("/api/baselines")
    def save_baseline(
        body: BaselineIn, session=admin, registry: Registry = registry_dep
    ) -> Dict[str, Any]:
        try:
            return baseline.set_baseline(
                registry,
                body.full_name,
                kind=body.kind or None,
                core_function=body.core_function,
                validation_approach=body.validation_approach,
                not_applicable=body.not_applicable,
                job_kinds=body.job_kinds,
            )
        except RegistryError as error:
            raise http_error(error) from error

    return router
