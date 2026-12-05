"""Admin routes for website environments. Mounted by ``create_app``, which
supplies the registry and signed-in-administrator dependencies.

There is no delete: retiring an environment stops its checks and keeps its
history."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from spark.api.catalog_routes import http_error
from spark.registry import Registry
from spark.registry.store import RegistryError
from spark.sites import store


class EnvironmentIn(BaseModel):
    kind: str = Field(max_length=20)
    url: str = Field(max_length=2048)


class EnvironmentPatch(BaseModel):
    kind: Optional[str] = Field(default=None, max_length=20)
    url: Optional[str] = Field(default=None, max_length=2048)
    enabled: Optional[bool] = None
    retired: Optional[bool] = None


def build_site_router(admin: Any, get_registry: Callable[..., Any]) -> APIRouter:
    router = APIRouter()
    registry_dep = Depends(get_registry)

    def run(action: Callable[[], Any]) -> Any:
        try:
            return action()
        except RegistryError as error:
            raise http_error(error) from error

    @router.get("/api/environments")
    def environments(
        include_retired: bool = False,
        session=admin,
        registry: Registry = registry_dep,
    ) -> List[Dict[str, Any]]:
        return store.list_environments(registry, include_retired=include_retired)

    @router.post("/api/applications/{application_id}/environments", status_code=201)
    def add_environment(
        application_id: int,
        body: EnvironmentIn,
        session=admin,
        registry: Registry = registry_dep,
    ) -> Dict[str, Any]:
        return run(
            lambda: store.add_environment(registry, application_id, body.kind, body.url)
        )

    @router.patch("/api/environments/{environment_id}")
    def edit_environment(
        environment_id: int,
        body: EnvironmentPatch,
        session=admin,
        registry: Registry = registry_dep,
    ) -> Dict[str, Any]:
        return run(
            lambda: store.update_environment(
                registry,
                environment_id,
                kind=body.kind,
                url=body.url,
                enabled=body.enabled,
                retired=body.retired,
            )
        )

    return router
