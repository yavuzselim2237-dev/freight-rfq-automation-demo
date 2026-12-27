"""Idempotency persistence backends (in-memory, atomic JSON file, SQLite) and hash-chained audit trail."""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import threading
from typing import Any
import uuid

from freight_rfq.models import AuditEvent
from freight_rfq.security import strip_invisible_and_nul


def compute_idempotency_key(payload: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 webhook deduplication key from canonical RFQ identity fields."""
    canonical = {
        "external_ref": strip_invisible_and_nul(str(payload.get("external_ref", ""))).strip(),
        "shipper_email": strip_invisible_and_nul(str(payload.get("shipper_email", ""))).strip().lower(),
        "origin_port": strip_invisible_and_nul(str(payload.get("origin_port", ""))).strip().upper(),
        "destination_port": strip_invisible_and_nul(str(payload.get("destination_port", ""))).strip().upper(),
        "mode": strip_invisible_and_nul(str(payload.get("mode", ""))).strip().upper(),
        "incoterms": strip_invisible_and_nul(str(payload.get("incoterms", ""))).strip().upper(),
        "weight_kg": strip_invisible_and_nul(str(payload.get("weight_kg", ""))).strip(),
        "volume_cbm": strip_invisible_and_nul(str(payload.get("volume_cbm", ""))).strip(),
        "container_count": strip_invisible_and_nul(str(payload.get("container_count", "1"))).strip(),
        "client_target_quote_usd": strip_invisible_and_nul(
            str(payload.get("client_target_quote_usd", ""))
        ).strip(),
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "rfq-" + hashlib.sha256(encoded).hexdigest()[:24]


class IdempotencyStore(ABC):
    """Abstract interface for SHA-256 webhook deduplication stores."""

    @abstractmethod
    def get(self, key: str) -> dict[str, Any] | None:
        """Retrieve a previously recorded result dict, or None if unseen."""

    @abstractmethod
    def put(self, key: str, value: dict[str, Any]) -> None:
        """Persist a result dict keyed by its SHA-256 idempotency key."""

    @abstractmethod
    def count(self) -> int:
        """Return number of deduplicated keys stored."""

    def close(self) -> None:
        """Optional resource cleanup hook."""


class InMemoryIdempotencyStore(IdempotencyStore):
    """Thread-safe in-memory idempotency store suitable for ephemeral runs and testing."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._records: dict[str, dict[str, Any]] = {}

    def get(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            rec = self._records.get(key)
            return json.loads(json.dumps(rec)) if rec is not None else None

    def put(self, key: str, value: dict[str, Any]) -> None:
        with self._lock:
            self._records[key] = json.loads(json.dumps(value))

    def count(self) -> int:
        with self._lock:
            return len(self._records)


class JsonFileIdempotencyStore(IdempotencyStore):
    """Atomic JSON-file idempotency store using temp-file write + os.replace."""

    def __init__(self, path: Path | str) -> None:
        self._path = Path(path)
        self._lock = threading.RLock()
        self._records: dict[str, dict[str, Any]] = {}
        if self._path.exists():
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError(f"Corrupted JSON idempotency ledger at {self._path}: expected JSON object")
            self._records = raw

    def get(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            rec = self._records.get(key)
            return json.loads(json.dumps(rec)) if rec is not None else None

    def put(self, key: str, value: dict[str, Any]) -> None:
        with self._lock:
            self._records[key] = json.loads(json.dumps(value))
            self._persist()

    def count(self) -> int:
        with self._lock:
            return len(self._records)

    def _persist(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._path.with_name(f"{self._path.name}.{uuid.uuid4().hex}.tmp")
        tmp_path.write_text(json.dumps(self._records, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp_path, self._path)


class SQLiteIdempotencyStore(IdempotencyStore):
    """Production-ready stdlib SQLite idempotency store with WAL mode and ACID transactions."""

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA synchronous=NORMAL;")
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS rfq_idempotency (
                idempotency_key TEXT PRIMARY KEY,
                routing_decision TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                created_at_utc TEXT NOT NULL
            )
            """
        )
        self._conn.commit()

    def get(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            cur = self._conn.execute(
                "SELECT payload_json FROM rfq_idempotency WHERE idempotency_key = ?",
                (key,),
            )
            row = cur.fetchone()
            return json.loads(row[0]) if row is not None else None

    def put(self, key: str, value: dict[str, Any]) -> None:
        with self._lock:
            serialized = json.dumps(value, sort_keys=True, separators=(",", ":"))
            now_utc = datetime.now(timezone.utc).isoformat()
            self._conn.execute(
                """
                INSERT OR REPLACE INTO rfq_idempotency
                    (idempotency_key, routing_decision, payload_json, created_at_utc)
                VALUES (?, ?, ?, ?)
                """,
                (key, str(value.get("routing_decision", "UNKNOWN")), serialized, now_utc),
            )
            self._conn.commit()

    def count(self) -> int:
        with self._lock:
            cur = self._conn.execute("SELECT COUNT(*) FROM rfq_idempotency")
            row = cur.fetchone()
            return int(row[0]) if row else 0

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self) -> SQLiteIdempotencyStore:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()


class AuditTrail:
    """
    Append-only structured audit logger with SHA-256 hash chaining.
    Optionally persists newline-delimited JSON (JSONL) records to disk.
    """

    GENESIS_HASH = "0" * 64

    def __init__(self, log_path: Path | str | None = None) -> None:
        self._log_path = Path(log_path) if log_path is not None else None
        self._lock = threading.RLock()
        self._events: list[AuditEvent] = []
        self._last_hash = self.GENESIS_HASH
        if self._log_path is not None and self._log_path.exists():
            self._load_existing()

    def _load_existing(self) -> None:
        assert self._log_path is not None
        lines = [ln for ln in self._log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        for line in lines:
            obj = json.loads(line)
            evt = AuditEvent(**obj)
            self._events.append(evt)
            self._last_hash = evt.event_hash

    @staticmethod
    def _compute_hash(event_body: dict[str, Any]) -> str:
        blob = json.dumps(event_body, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(blob).hexdigest()

    def record(
        self,
        *,
        idempotency_key: str,
        routing_decision: str,
        duplicate_suppressed: bool,
        lane_key: str | None,
        mode: str | None,
        carrier_floor_usd: str | None,
        recommended_quote_usd: str | None,
        gross_margin_pct: str | None,
        reasons: list[str],
        security_flags: list[str],
    ) -> AuditEvent:
        with self._lock:
            event_id = f"aud-{len(self._events) + 1:06d}"
            timestamp_utc = datetime.now(timezone.utc).isoformat()
            body = {
                "event_id": event_id,
                "timestamp_utc": timestamp_utc,
                "idempotency_key": idempotency_key,
                "routing_decision": routing_decision,
                "duplicate_suppressed": duplicate_suppressed,
                "lane_key": lane_key,
                "mode": mode,
                "carrier_floor_usd": carrier_floor_usd,
                "recommended_quote_usd": recommended_quote_usd,
                "gross_margin_pct": gross_margin_pct,
                "reasons": list(reasons),
                "security_flags": list(security_flags),
                "prev_hash": self._last_hash,
            }
            event_hash = self._compute_hash(body)
            event = AuditEvent(**body, event_hash=event_hash)
            self._events.append(event)
            self._last_hash = event_hash
            if self._log_path is not None:
                self._log_path.parent.mkdir(parents=True, exist_ok=True)
                with self._log_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(event.to_dict(), sort_keys=True) + "\n")
            return event

    def events(self, limit: int | None = None) -> list[AuditEvent]:
        with self._lock:
            if limit is None:
                return list(self._events)
            return list(self._events[-limit:])

    def verify_chain(self) -> bool:
        """Verify cryptographic continuity of the audit chain."""
        with self._lock:
            expected_prev = self.GENESIS_HASH
            for evt in self._events:
                if evt.prev_hash != expected_prev:
                    return False
                body = evt.to_dict()
                recorded_hash = body.pop("event_hash")
                if self._compute_hash(body) != recorded_hash:
                    return False
                expected_prev = recorded_hash
            return True
