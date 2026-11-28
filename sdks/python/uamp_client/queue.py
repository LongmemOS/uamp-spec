from __future__ import annotations

import json
import os
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable, Deque, Dict, List, Optional, Union

from .models import UampError


@dataclass
class QueuedIngestItem:
    idempotency_key: str
    payload: Dict[str, Any]
    consistency: str = "strong"
    attempts: int = 1
    next_retry_at: float = 0.0

    def to_json_dict(self) -> Dict[str, Any]:
        return {
            "idempotency_key": self.idempotency_key,
            "payload": self.payload,
            "consistency": self.consistency,
            "attempts": self.attempts,
            "next_retry_at": self.next_retry_at,
        }

    @classmethod
    def from_json_dict(cls, data: Dict[str, Any]) -> "QueuedIngestItem":
        return cls(
            idempotency_key=str(data["idempotency_key"]),
            payload=dict(data["payload"]),
            consistency=str(data.get("consistency", "strong")),
            attempts=int(data.get("attempts", 1)),
            next_retry_at=float(data.get("next_retry_at", 0.0)),
        )


@dataclass(frozen=True)
class FlushReport:
    succeeded: int
    rescheduled: int
    dropped: int
    remaining: int


class BoundedRetryQueue:
    """Thread-safe bounded ring-buffer retry queue with exponential backoff."""

    def __init__(
        self,
        max_size: int = 1000,
        *,
        base_delay_s: float = 0.1,
        max_delay_s: float = 30.0,
        spool_path: Optional[Union[str, Path]] = None,
    ) -> None:
        if max_size < 1:
            raise ValueError("max_size must be >= 1")
        self.max_size = max_size
        self.base_delay_s = max(0.001, base_delay_s)
        self.max_delay_s = max(self.base_delay_s, max_delay_s)
        self.spool_path = Path(spool_path) if spool_path is not None else None
        self._lock = threading.Lock()
        self._queue: Deque[QueuedIngestItem] = deque(maxlen=max_size)
        if self.spool_path is not None and self.spool_path.exists():
            self._load_disk()

    def compute_backoff_s(self, attempts: int) -> float:
        exp = max(0, attempts - 1)
        return min(self.max_delay_s, self.base_delay_s * (2 ** min(exp, 16)))

    def __len__(self) -> int:
        with self._lock:
            return len(self._queue)

    def items(self) -> List[QueuedIngestItem]:
        with self._lock:
            return list(self._queue)

    def enqueue(
        self,
        idempotency_key: str,
        payload: Dict[str, Any],
        *,
        consistency: str = "strong",
        now_s: Optional[float] = None,
    ) -> QueuedIngestItem:
        now = time.time() if now_s is None else now_s
        with self._lock:
            for existing in self._queue:
                if existing.idempotency_key == idempotency_key:
                    return existing
            item = QueuedIngestItem(
                idempotency_key=idempotency_key,
                payload=dict(payload),
                consistency=consistency,
                attempts=1,
                next_retry_at=now + self.compute_backoff_s(1),
            )
            self._queue.append(item)
            self._persist_disk()
            return item

    def flush_sync(
        self,
        sender: Callable[[QueuedIngestItem], Any],
        *,
        force: bool = False,
        now_s: Optional[float] = None,
    ) -> FlushReport:
        now = time.time() if now_s is None else now_s
        with self._lock:
            snapshot = list(self._queue)

        succeeded = 0
        rescheduled = 0
        dropped = 0

        for item in snapshot:
            if not force and item.next_retry_at > now:
                continue
            try:
                sender(item)
                self._remove(item.idempotency_key)
                succeeded += 1
            except UampError as err:
                if err.transient:
                    self._reschedule(item.idempotency_key, now)
                    rescheduled += 1
                else:
                    self._remove(item.idempotency_key)
                    dropped += 1
            except Exception:
                self._reschedule(item.idempotency_key, now)
                rescheduled += 1

        return FlushReport(
            succeeded=succeeded,
            rescheduled=rescheduled,
            dropped=dropped,
            remaining=len(self),
        )

    async def flush_async(
        self,
        sender: Callable[[QueuedIngestItem], Awaitable[Any]],
        *,
        force: bool = False,
        now_s: Optional[float] = None,
    ) -> FlushReport:
        now = time.time() if now_s is None else now_s
        with self._lock:
            snapshot = list(self._queue)

        succeeded = 0
        rescheduled = 0
        dropped = 0

        for item in snapshot:
            if not force and item.next_retry_at > now:
                continue
            try:
                await sender(item)
                self._remove(item.idempotency_key)
                succeeded += 1
            except UampError as err:
                if err.transient:
                    self._reschedule(item.idempotency_key, now)
                    rescheduled += 1
                else:
                    self._remove(item.idempotency_key)
                    dropped += 1
            except Exception:
                self._reschedule(item.idempotency_key, now)
                rescheduled += 1

        return FlushReport(
            succeeded=succeeded,
            rescheduled=rescheduled,
            dropped=dropped,
            remaining=len(self),
        )

    def _remove(self, idempotency_key: str) -> None:
        with self._lock:
            self._queue = deque(
                (it for it in self._queue if it.idempotency_key != idempotency_key),
                maxlen=self.max_size,
            )
            self._persist_disk()

    def _reschedule(self, idempotency_key: str, now_s: float) -> None:
        with self._lock:
            for it in self._queue:
                if it.idempotency_key == idempotency_key:
                    it.attempts += 1
                    it.next_retry_at = now_s + self.compute_backoff_s(it.attempts)
                    break
            self._persist_disk()

    def _load_disk(self) -> None:
        assert self.spool_path is not None
        try:
            with self.spool_path.open("r", encoding="utf-8") as fh:
                for line in fh:
                    stripped = line.strip()
                    if not stripped:
                        continue
                    try:
                        obj = json.loads(stripped)
                        self._queue.append(QueuedIngestItem.from_json_dict(obj))
                    except (ValueError, KeyError):
                        continue
        except OSError:
            pass

    def _persist_disk(self) -> None:
        if self.spool_path is None:
            return
        self.spool_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.spool_path.with_suffix(self.spool_path.suffix + ".tmp")
        lines = [json.dumps(it.to_json_dict(), separators=(",", ":")) for it in self._queue]
        tmp.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        os.replace(tmp, self.spool_path)
