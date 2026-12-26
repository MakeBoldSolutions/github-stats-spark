"""Authenticated, CSRF-protected infrastructure inventory endpoints."""

from typing import Any, Callable

from fastapi import APIRouter, Depends

from spark.api.catalog_routes import http_error
from spark.infrastructure import store, sync
from spark.infrastructure.models import ImportRequest, PropertyPatch
from spark.registry import Registry
from spark.registry.store import RegistryError


def build_infrastructure_router(admin: Any, get_registry: Callable) -> APIRouter:
    router = APIRouter()
    registry_dep = Depends(get_registry)

    def run(action):
        try:
            return action()
        except RegistryError as error:
            raise http_error(error) from error

    @router.get("/api/infrastructure")
    def inventory(session=admin, registry: Registry = registry_dep):
        return sync.enrich(registry, store.inventory(registry))

    @router.post("/api/infrastructure/preview")
    def preview(body: ImportRequest, session=admin, registry: Registry = registry_dep):
        return run(lambda: store.preview(registry, body.inventory))

    @router.post("/api/infrastructure/imports")
    def import_snapshot(
        body: ImportRequest, session=admin, registry: Registry = registry_dep
    ):
        return run(
            lambda: store.import_snapshot(
                registry, body.inventory, private_inventory=body.private_inventory
            )
        )

    @router.patch("/api/infrastructure/properties/{property_id}")
    def update_property(
        property_id: int,
        body: PropertyPatch,
        session=admin,
        registry: Registry = registry_dep,
    ):
        run(lambda: store.update_property(registry, property_id, body))
        return sync.enrich(registry, store.inventory(registry))

    @router.post("/api/infrastructure/properties/{property_id}/application")
    def create_application(
        property_id: int, session=admin, registry: Registry = registry_dep
    ):
        run(lambda: store.create_application(registry, property_id))
        return sync.enrich(registry, store.inventory(registry))

    return router
