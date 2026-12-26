"""Bounded report ingestion using server-scoped credentials, separate from browser sessions."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, ValidationError

from spark.infrastructure import store, sync
from spark.infrastructure.models import Server, Snapshot
from spark.registry.store import RegistryError


class Enrollment(Server):
    property_keys: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=180)]],
        Field(min_length=1, max_length=500),
    ]


def build_agent_router(admin, get_registry):
    router = APIRouter()

    @router.post("/api/infrastructure/agents")
    def enroll(body: Enrollment, session=admin, registry=Depends(get_registry)):
        return sync.enroll(registry, body.key, body.computer_name, body.property_keys)

    @router.delete("/api/infrastructure/agents/{server_key}")
    def revoke(server_key: str, session=admin, registry=Depends(get_registry)):
        with registry.conn:
            registry.conn.execute(
                "DELETE FROM infrastructure_agent WHERE server_key=?", (server_key,)
            )
        return {"revoked": True}

    @router.post("/api/infrastructure/agent-reports")
    async def ingest(request: Request, registry=Depends(get_registry)):
        token = request.headers.get("authorization", "")
        if not token.startswith("Bearer ") or len(token) > 200:
            raise HTTPException(401, "agent credential required")
        # Refuse unknown agents before reading or parsing anything they send.
        try:
            sync.find_agent(registry, token[7:])
        except PermissionError as error:
            raise HTTPException(401, str(error)) from error
        # Bound streamed bodies as well as requests with Content-Length.
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 1_000_000:
                raise HTTPException(413, "report exceeds 1 MB")
        try:
            report = Snapshot.model_validate_json(bytes(raw))
            key = sync.authenticate(registry, token[7:], report)
            result = store.import_snapshot(registry, report, private_inventory=True)
            with registry.conn:
                registry.conn.execute(
                    "UPDATE infrastructure_agent SET last_received_at=? WHERE server_key=?",
                    (sync.stamp(), key),
                )
            return {"accepted": True, "import_id": result["import_id"]}
        except PermissionError as error:
            raise HTTPException(401, str(error)) from error
        except (ValidationError, RegistryError, ValueError) as error:
            # Do not echo input or validation details containing private fields.
            raise HTTPException(
                422,
                "Report rejected: check schema, timestamp and registered property identities.",
            ) from error

    return router
