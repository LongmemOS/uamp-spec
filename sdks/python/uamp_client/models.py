from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


@dataclass(frozen=True)
class ProblemDetails:
    """RFC 7807 Problem Details error payload returned by UAMP v0.2."""

    type: str
    title: str
    status: int
    detail: str
    error_code: str
    instance: Optional[str] = None
    extra: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Dict[str, Any], default_status: int = 500) -> "ProblemDetails":
        known = {"type", "title", "status", "detail", "error_code", "instance"}
        extra = {k: v for k, v in data.items() if k not in known}
        return cls(
            type=str(data.get("type", "about:blank")),
            title=str(data.get("title", "UAMP Error")),
            status=int(data.get("status", default_status)),
            detail=str(data.get("detail", "")),
            error_code=str(data.get("error_code", "UNKNOWN_ERROR")),
            instance=data.get("instance"),
            extra=extra,
        )


class UampError(Exception):
    """Exception raised for UAMP HTTP/network failures."""

    def __init__(
        self,
        message: str,
        *,
        status: int = 0,
        error_code: str = "TRANSPORT_ERROR",
        problem: Optional[ProblemDetails] = None,
        transient: bool = False,
        queued: bool = False,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.error_code = error_code
        self.problem = problem
        self.transient = transient
        self.queued = queued


@dataclass(frozen=True)
class HealthResponse:
    status: str
    service: str
    version: str
    embedded_models: Optional[bool] = None
    license_state: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "HealthResponse":
        return cls(
            status=str(data["status"]),
            service=str(data["service"]),
            version=str(data["version"]),
            embedded_models=data.get("embedded_models"),
            license_state=data.get("license_state"),
        )


@dataclass(frozen=True)
class IngestRequest:
    write_scope: str
    raw_payload: str
    classification: str = "internal"
    actor_id: Optional[str] = None
    source_runtime: Optional[str] = None
    event_kind: str = "user_turn"
    effective_at: Optional[str] = None
    supersedes_event_id: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "write_scope": self.write_scope,
            "raw_payload": self.raw_payload,
            "classification": self.classification,
            "event_kind": self.event_kind,
        }
        if self.actor_id is not None:
            payload["actor_id"] = self.actor_id
        if self.source_runtime is not None:
            payload["source_runtime"] = self.source_runtime
        if self.effective_at is not None:
            payload["effective_at"] = self.effective_at
        if self.supersedes_event_id is not None:
            payload["supersedes_event_id"] = self.supersedes_event_id
        if self.metadata is not None:
            payload["metadata"] = self.metadata
        return payload


@dataclass(frozen=True)
class IngestResponse:
    event_id: str
    logical_seq: int
    write_scope: str
    payload_sha256: str
    utf8_byte_len: int
    committed_at: str
    idempotency_replayed: bool

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "IngestResponse":
        return cls(
            event_id=str(data["event_id"]),
            logical_seq=int(data["logical_seq"]),
            write_scope=str(data["write_scope"]),
            payload_sha256=str(data["payload_sha256"]),
            utf8_byte_len=int(data["utf8_byte_len"]),
            committed_at=str(data["committed_at"]),
            idempotency_replayed=bool(data["idempotency_replayed"]),
        )


@dataclass(frozen=True)
class RecallRequest:
    query: str
    read_scopes: List[str] = field(default_factory=list)
    max_classification: str = "restricted"
    top_k: int = 10
    as_of: Optional[str] = None
    include_superseded: bool = False

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "query": self.query,
            "read_scopes": list(self.read_scopes),
            "max_classification": self.max_classification,
            "top_k": self.top_k,
            "include_superseded": self.include_superseded,
        }
        if self.as_of is not None:
            payload["as_of"] = self.as_of
        return payload


@dataclass(frozen=True)
class RecallItem:
    event_id: str
    source_scope: str
    classification: Optional[str]
    version_state: str
    superseded_by: Optional[str]
    effective_at: str
    utf8_byte_span: Tuple[int, int]
    excerpt: str
    sha256_digest: str

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RecallItem":
        span = data["utf8_byte_span"]
        return cls(
            event_id=str(data["event_id"]),
            source_scope=str(data["source_scope"]),
            classification=data.get("classification"),
            version_state=str(data["version_state"]),
            superseded_by=data.get("superseded_by"),
            effective_at=str(data["effective_at"]),
            utf8_byte_span=(int(span[0]), int(span[1])),
            excerpt=str(data["excerpt"]),
            sha256_digest=str(data["sha256_digest"]),
        )


@dataclass(frozen=True)
class RecallResponse:
    items: List[RecallItem]
    server_logical_seq: int
    recall_latency_ms: float

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RecallResponse":
        return cls(
            items=[RecallItem.from_dict(it) for it in data.get("items", [])],
            server_logical_seq=int(data["server_logical_seq"]),
            recall_latency_ms=float(data["recall_latency_ms"]),
        )


@dataclass(frozen=True)
class VerifyRequest:
    event_id: str
    expected_sha256: str
    utf8_byte_span: Optional[Tuple[int, int]] = None

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "event_id": self.event_id,
            "expected_sha256": self.expected_sha256,
        }
        if self.utf8_byte_span is not None:
            payload["utf8_byte_span"] = [
                int(self.utf8_byte_span[0]),
                int(self.utf8_byte_span[1]),
            ]
        return payload


@dataclass(frozen=True)
class VerifyResponse:
    verified: bool
    recomputed_sha256: str
    raw_span_text: str
    scope_uri: str

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "VerifyResponse":
        return cls(
            verified=bool(data["verified"]),
            recomputed_sha256=str(data["recomputed_sha256"]),
            raw_span_text=str(data["raw_span_text"]),
            scope_uri=str(data["scope_uri"]),
        )


@dataclass(frozen=True)
class AuthorizedScopesResponse:
    actor_id: str
    read_scopes: List[str]
    write_scopes: List[str]
    max_classification: str

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AuthorizedScopesResponse":
        return cls(
            actor_id=str(data["actor_id"]),
            read_scopes=[str(s) for s in data.get("read_scopes", [])],
            write_scopes=[str(s) for s in data.get("write_scopes", [])],
            max_classification=str(data["max_classification"]),
        )
