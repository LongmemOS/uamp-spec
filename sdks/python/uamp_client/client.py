from __future__ import annotations

import asyncio
import hashlib
import json
import time
import urllib.error
import urllib.request
import uuid
from typing import Any, Dict, Optional, Union

from .models import (
    AuthorizedScopesResponse,
    HealthResponse,
    IngestRequest,
    IngestResponse,
    ProblemDetails,
    RecallRequest,
    RecallResponse,
    UampError,
    VerifyRequest,
    VerifyResponse,
)
from .queue import BoundedRetryQueue, FlushReport, QueuedIngestItem


def generate_idempotency_key(
    write_scope: str,
    raw_payload: str,
    *,
    actor_id: Optional[str] = None,
    nonce: Optional[str] = None,
) -> str:
    """Generates a deterministic 64-char SHA-256 Idempotency-Key."""
    effective_nonce = nonce if nonce is not None else str(uuid.uuid4())
    raw = f"{write_scope}\0{actor_id or ''}\0{raw_payload}\0{effective_nonce}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _is_transient_status(status: int) -> bool:
    return status == 429 or 500 <= status <= 599


class UampClient:
    """Synchronous stdlib client for LongMemOS UAMP v0.2."""

    def __init__(
        self,
        base_url: str,
        token: str = "",
        *,
        runtime: str = "custom",
        consistency: str = "strong",
        timeout: float = 10.0,
        retry_queue: Optional[BoundedRetryQueue] = None,
        max_retries: int = 0,
        retry_base_delay_s: float = 0.05,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.runtime = runtime
        self.consistency = consistency
        self.timeout = timeout
        self.retry_queue = retry_queue
        self.max_retries = max(0, max_retries)
        self.retry_base_delay_s = max(0.001, retry_base_delay_s)

    def _build_headers(
        self,
        *,
        idempotency_key: Optional[str] = None,
        consistency: Optional[str] = None,
        include_json_content: bool = False,
    ) -> Dict[str, str]:
        headers: Dict[str, str] = {
            "Accept": "application/json",
            "X-LMOS-Runtime": self.runtime,
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if include_json_content:
            headers["Content-Type"] = "application/json"
        if consistency is not None:
            headers["X-LMOS-Consistency"] = consistency
        if idempotency_key is not None:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        body: Optional[Dict[str, Any]] = None,
        idempotency_key: Optional[str] = None,
        consistency: Optional[str] = None,
    ) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = self._build_headers(
            idempotency_key=idempotency_key,
            consistency=consistency,
            include_json_content=body is not None,
        )
        req = urllib.request.Request(url=url, data=data, headers=headers, method=method)

        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw_bytes = resp.read()
                if not raw_bytes:
                    return {}
                return dict(json.loads(raw_bytes.decode("utf-8")))
        except urllib.error.HTTPError as exc:
            raw_err = exc.read().decode("utf-8", errors="replace")
            problem: Optional[ProblemDetails] = None
            error_code = f"HTTP_{exc.code}"
            detail = raw_err
            try:
                parsed = json.loads(raw_err)
                if isinstance(parsed, dict) and "error_code" in parsed:
                    problem = ProblemDetails.from_dict(parsed, default_status=exc.code)
                    error_code = problem.error_code
                    detail = problem.detail or problem.title
            except ValueError:
                pass
            raise UampError(
                f"UAMP {method} {path} failed ({exc.code} {error_code}): {detail}",
                status=exc.code,
                error_code=error_code,
                problem=problem,
                transient=_is_transient_status(exc.code),
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise UampError(
                f"UAMP {method} {path} transport error: {exc}",
                status=0,
                error_code="TRANSPORT_ERROR",
                transient=True,
            ) from exc

    def health(self) -> HealthResponse:
        data = self._request_json("GET", "/v2/health")
        return HealthResponse.from_dict(data)

    def list_scopes(self) -> AuthorizedScopesResponse:
        data = self._request_json("GET", "/v2/memories/scopes")
        return AuthorizedScopesResponse.from_dict(data)

    def ingest(
        self,
        request: Union[IngestRequest, Dict[str, Any]],
        *,
        idempotency_key: Optional[str] = None,
        consistency: Optional[str] = None,
        queue_on_transient_failure: bool = True,
    ) -> IngestResponse:
        payload = request.to_dict() if isinstance(request, IngestRequest) else dict(request)
        if "source_runtime" not in payload:
            payload["source_runtime"] = self.runtime
        eff_key = idempotency_key or generate_idempotency_key(
            str(payload.get("write_scope", "")),
            str(payload.get("raw_payload", "")),
            actor_id=payload.get("actor_id"),
        )
        eff_consistency = consistency or self.consistency

        last_err: Optional[UampError] = None
        for attempt in range(self.max_retries + 1):
            try:
                data = self._request_json(
                    "POST",
                    "/v2/memories/ingest",
                    body=payload,
                    idempotency_key=eff_key,
                    consistency=eff_consistency,
                )
                return IngestResponse.from_dict(data)
            except UampError as err:
                last_err = err
                if not err.transient or attempt >= self.max_retries:
                    break
                time.sleep(self.retry_base_delay_s * (2 ** attempt))

        assert last_err is not None
        if last_err.transient and queue_on_transient_failure and self.retry_queue is not None:
            self.retry_queue.enqueue(eff_key, payload, consistency=eff_consistency)
            last_err.queued = True
        raise last_err

    def recall(self, request: Union[RecallRequest, Dict[str, Any]]) -> RecallResponse:
        payload = request.to_dict() if isinstance(request, RecallRequest) else dict(request)
        data = self._request_json("POST", "/v2/memories/recall", body=payload)
        return RecallResponse.from_dict(data)

    def verify(self, request: Union[VerifyRequest, Dict[str, Any]]) -> VerifyResponse:
        payload = request.to_dict() if isinstance(request, VerifyRequest) else dict(request)
        data = self._request_json("POST", "/v2/memories/verify", body=payload)
        return VerifyResponse.from_dict(data)

    def flush_retry_queue(self, *, force: bool = False) -> FlushReport:
        if self.retry_queue is None:
            return FlushReport(succeeded=0, rescheduled=0, dropped=0, remaining=0)

        def _send(item: QueuedIngestItem) -> IngestResponse:
            data = self._request_json(
                "POST",
                "/v2/memories/ingest",
                body=item.payload,
                idempotency_key=item.idempotency_key,
                consistency=item.consistency,
            )
            return IngestResponse.from_dict(data)

        return self.retry_queue.flush_sync(_send, force=force)


class AsyncUampClient:
    """Asynchronous stdlib client for LongMemOS UAMP v0.2."""

    def __init__(
        self,
        base_url: str,
        token: str = "",
        *,
        runtime: str = "custom",
        consistency: str = "strong",
        timeout: float = 10.0,
        retry_queue: Optional[BoundedRetryQueue] = None,
        max_retries: int = 0,
        retry_base_delay_s: float = 0.05,
    ) -> None:
        self._sync = UampClient(
            base_url=base_url,
            token=token,
            runtime=runtime,
            consistency=consistency,
            timeout=timeout,
            retry_queue=retry_queue,
            max_retries=0,
            retry_base_delay_s=retry_base_delay_s,
        )
        self.max_retries = max(0, max_retries)
        self.retry_base_delay_s = max(0.001, retry_base_delay_s)

    @property
    def retry_queue(self) -> Optional[BoundedRetryQueue]:
        return self._sync.retry_queue

    async def health(self) -> HealthResponse:
        return await asyncio.to_thread(self._sync.health)

    async def list_scopes(self) -> AuthorizedScopesResponse:
        return await asyncio.to_thread(self._sync.list_scopes)

    async def ingest(
        self,
        request: Union[IngestRequest, Dict[str, Any]],
        *,
        idempotency_key: Optional[str] = None,
        consistency: Optional[str] = None,
        queue_on_transient_failure: bool = True,
    ) -> IngestResponse:
        payload = request.to_dict() if isinstance(request, IngestRequest) else dict(request)
        if "source_runtime" not in payload:
            payload["source_runtime"] = self._sync.runtime
        eff_key = idempotency_key or generate_idempotency_key(
            str(payload.get("write_scope", "")),
            str(payload.get("raw_payload", "")),
            actor_id=payload.get("actor_id"),
        )
        eff_consistency = consistency or self._sync.consistency

        last_err: Optional[UampError] = None
        for attempt in range(self.max_retries + 1):
            try:
                return await asyncio.to_thread(
                    self._sync.ingest,
                    payload,
                    idempotency_key=eff_key,
                    consistency=eff_consistency,
                    queue_on_transient_failure=False,
                )
            except UampError as err:
                last_err = err
                if not err.transient or attempt >= self.max_retries:
                    break
                await asyncio.sleep(self.retry_base_delay_s * (2 ** attempt))

        assert last_err is not None
        if (
            last_err.transient
            and queue_on_transient_failure
            and self._sync.retry_queue is not None
        ):
            self._sync.retry_queue.enqueue(eff_key, payload, consistency=eff_consistency)
            last_err.queued = True
        raise last_err

    async def recall(self, request: Union[RecallRequest, Dict[str, Any]]) -> RecallResponse:
        return await asyncio.to_thread(self._sync.recall, request)

    async def verify(self, request: Union[VerifyRequest, Dict[str, Any]]) -> VerifyResponse:
        return await asyncio.to_thread(self._sync.verify, request)

    async def flush_retry_queue(self, *, force: bool = False) -> FlushReport:
        if self._sync.retry_queue is None:
            return FlushReport(succeeded=0, rescheduled=0, dropped=0, remaining=0)

        async def _send(item: QueuedIngestItem) -> IngestResponse:
            return await asyncio.to_thread(
                self._sync.ingest,
                item.payload,
                idempotency_key=item.idempotency_key,
                consistency=item.consistency,
                queue_on_transient_failure=False,
            )

        return await self._sync.retry_queue.flush_async(_send, force=force)
