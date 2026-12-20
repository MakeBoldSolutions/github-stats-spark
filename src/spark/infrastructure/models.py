"""Bounded, allowlisted inputs for private inventory snapshots and edits."""

from __future__ import annotations

import re
from datetime import date
from typing import Annotated, Literal, Optional
from urllib.parse import urlsplit

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

Text = Annotated[str, Field(max_length=2048)]
RepoName = Annotated[
    str, Field(pattern=r"^[A-Za-z0-9-]+/[A-Za-z0-9_.-]+$", max_length=200)
]
Lifecycle = Literal[
    "active",
    "review",
    "retired",
    "active-consolidated-demo",
    "outside-current-consolidation",
    "redirect-pending",
    "redirect-live-origin-retirement-pending",
    "package-migration-pending",
    "archive-ready",
]


def web_url(value: Optional[str]) -> Optional[str]:
    """Accept display links without credentials or executable URL schemes."""
    if not value:
        return None
    parts = urlsplit(value)
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or parts.username
        or parts.password
    ):
        raise ValueError("use an http(s) URL without embedded credentials")
    return value


class Input(BaseModel):
    """Unknown snapshot fields are discarded, never stored or re-exported."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


class DNS(Input):
    type: Literal["A", "AAAA", "CNAME"]
    target: Annotated[str, Field(min_length=1, max_length=1024)]
    proxied: bool
    ttl: Annotated[str | int, Field(union_mode="left_to_right")]
    observed_on: date


class Hostname(Input):
    hostname: Annotated[str, Field(min_length=1, max_length=253)]
    cloudflare: Optional[DNS] = None
    dns_verification: Literal[
        "matched-record", "no-exact-record-found", "zone-not-reviewed"
    ]

    @field_validator("hostname")
    @classmethod
    def valid_hostname(cls, value):
        value = value.rstrip(".").lower()
        if not all(
            re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
            for part in value.split(".")
        ):
            raise ValueError("hostname must contain valid DNS labels")
        return value


class IIS(Input):
    site_id: int = Field(gt=0)
    site_name: Annotated[str, Field(min_length=1, max_length=200)]
    state_at_export: Annotated[str, Field(max_length=40)]
    physical_path: Annotated[str, Field(max_length=1024)]
    application_pool: Annotated[str, Field(max_length=200)]
    bindings: list[Text] = Field(max_length=100)
    hostless_bindings: Optional[Text] = None


class Relationship(Input):
    confidence: Literal[
        "matched", "matched-family", "candidate", "unknown", "ambiguous"
    ]
    candidates: list[RepoName] = Field(default_factory=list, max_length=20)
    deployed_commit_verified: bool = False


class Consolidation(Input):
    status: Lifecycle
    replacement_url: Optional[Text] = None

    _url = field_validator("replacement_url")(web_url)


class Runtime(Input):
    source_target: Optional[Annotated[str, Field(max_length=80)]] = None
    public_runtime: Optional[Annotated[str, Field(max_length=80)]] = None
    runtime_verification: Literal["public-endpoint", "not-verified"] = "not-verified"


class Server(Input):
    key: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}$")]
    computer_name: Annotated[str, Field(min_length=1, max_length=120)]


class Deployment(Input):
    target_framework: Optional[Annotated[str, Field(max_length=80)]] = None
    assembly: Optional[Annotated[str, Field(max_length=200)]] = None
    product_version: Optional[Annotated[str, Field(max_length=200)]] = None
    commit_sha: Optional[Annotated[str, Field(pattern=r"^[a-fA-F0-9]{40}$")]] = None
    assembly_sha256: Optional[Annotated[str, Field(pattern=r"^[a-fA-F0-9]{64}$")]] = (
        None
    )
    evidence: Literal["assembly-version", "not-reported"] = "not-reported"


class TransitionRun(Input):
    plan_id: Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
    status: Literal[
        "Moving", "Accepted", "RestoredBeforeActivation", "RolledBack", "NeedsAttention"
    ]
    step: Annotated[str, Field(max_length=60)] = ""
    started_at: AwareDatetime
    completed_at: Optional[AwareDatetime] = None
    previous_path: Annotated[str, Field(max_length=1024)]
    release_path: Annotated[str, Field(max_length=1024)]
    restore_test_status: Literal[
        "Restore test passed",
        "Restore test waived by owner",
        "Not recorded (older toolkit)",
    ]

    @model_validator(mode="after")
    def valid_times(self):
        if self.completed_at and self.completed_at < self.started_at:
            raise ValueError("run completion precedes its start")
        return self


class Site(Input):
    inventory_key: Annotated[str, Field(min_length=1, max_length=180)]
    iis: IIS
    hostnames: list[Hostname] = Field(min_length=0, max_length=100)
    repository_relationship: Relationship
    consolidation: Consolidation
    runtime: Runtime = Field(default_factory=Runtime)
    deployment: Optional[Deployment] = None
    transition_runs: list[TransitionRun] = Field(default_factory=list, max_length=20)


class Repository(Input):
    nameWithOwner: RepoName
    isPrivate: bool


class Snapshot(Input):
    schema_version: Literal[1, 2]
    observed_on: date
    visibility: Literal["self-hosted-authenticated-admin-only"]
    repositories: list[Repository] = Field(default_factory=list, max_length=2000)
    iis_sites: list[Site] = Field(min_length=1, max_length=500)
    server: Optional[Server] = None
    observed_at: Optional[AwareDatetime] = None

    @model_validator(mode="after")
    def distinct_keys(self):
        if self.schema_version == 2:
            if not self.server or not self.observed_at:
                raise ValueError(
                    "VM reports require server identity and observation timestamp"
                )
            if self.observed_at.date() != self.observed_on:
                raise ValueError("VM report observation dates disagree")
        elif (
            self.server
            or self.observed_at
            or any(s.deployment or s.transition_runs for s in self.iis_sites)
        ):
            raise ValueError("deployment/run observations require schema version 2")
        keys = [site.inventory_key for site in self.iis_sites]
        repos = [repo.nameWithOwner.lower() for repo in self.repositories]
        ids = [site.iis.site_id for site in self.iis_sites]
        if (
            len(keys) != len(set(keys))
            or len(repos) != len(set(repos))
            or len(ids) != len(set(ids))
        ):
            raise ValueError(
                "snapshot contains duplicate property keys or repository names"
            )
        return self


class ImportRequest(Input):
    inventory: Snapshot
    private_inventory: bool = False


class PropertyPatch(BaseModel):
    """Curated fields are separate from imported facts and survive refreshes."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: Optional[Annotated[str, Field(min_length=1, max_length=120)]] = None
    application_id: Optional[int] = Field(default=None, gt=0)
    repository_name: Optional[RepoName] = None
    status: Optional[Lifecycle] = None
    next_action: Optional[Annotated[str, Field(max_length=2000)]] = None
    replacement_url: Optional[Text] = None

    _url = field_validator("replacement_url")(web_url)

    @model_validator(mode="after")
    def nonnull_required_fields(self):
        if any(
            getattr(self, key) is None
            for key in self.model_fields_set & {"name", "status", "next_action"}
        ):
            raise ValueError("name, status and next action cannot be null")
        return self
