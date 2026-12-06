"""Trace writer (M13). Every step, tool call and model call becomes one TraceRecord with its full
input and output, so a run can be replayed later from recorded results (Guide §7).

Where a record goes:
  * always: one JSON log line on stdout (the cluster's log collector keeps it);
  * TRACE_DIR set or no TRACE_URL: appended to $TRACE_DIR/<run_id>.jsonl (local dev, tests);
  * TRACE_URL set: shipped to the trace service (POST /trace) by a background thread, in batches, so
    a slow or missing trace service never slows a run down. Records that cannot be shipped are
    logged and dropped after a few attempts; stdout still has them."""

import atexit
import json
import logging
import os
import queue
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from contracts import TraceKind, TraceRecord

log = logging.getLogger("trace")
_lock = threading.Lock()


class _Shipper:
    """Background sender to the trace service. One per process."""

    BATCH = 50
    ATTEMPTS = 3

    def __init__(self, url: str) -> None:
        import httpx

        self.url = url.rstrip("/") + "/trace"
        self.q: queue.Queue[str | None] = queue.Queue(maxsize=10_000)
        self.client = httpx.Client(timeout=5.0)
        self.thread = threading.Thread(target=self._loop, name="trace-shipper", daemon=True)
        self.thread.start()
        atexit.register(self.flush)

    def put(self, line: str) -> None:
        try:
            self.q.put_nowait(line)
        except queue.Full:
            log.warning("trace queue full; record dropped (stdout keeps it)")

    def _take(self) -> list[str]:
        first = self.q.get()
        if first is None:
            return []
        batch = [first]
        while len(batch) < self.BATCH:
            try:
                nxt = self.q.get_nowait()
            except queue.Empty:
                break
            if nxt is None:
                break
            batch.append(nxt)
        return batch

    def _send(self, batch: list[str]) -> None:
        body = "[" + ",".join(batch) + "]"
        for attempt in range(self.ATTEMPTS):
            try:
                r = self.client.post(self.url, content=body, headers={"content-type": "application/json"})
                if r.status_code < 500:
                    if r.status_code >= 400:
                        log.warning("trace service refused %d records: %s", len(batch), r.text[:200])
                    return
            except Exception as e:  # network errors must never reach the caller
                log.debug("trace ship attempt %d failed: %s", attempt + 1, e)
            time.sleep(0.5 * (2**attempt))
        log.warning("could not ship %d trace records to %s", len(batch), self.url)

    def _loop(self) -> None:
        while True:
            batch = self._take()
            if not batch:
                return
            self._send(batch)

    def flush(self, timeout: float = 5.0) -> None:
        """Send what is queued (used at exit and by tests)."""
        end = time.monotonic() + timeout
        while not self.q.empty() and time.monotonic() < end:
            time.sleep(0.05)


_shipper: _Shipper | None = None
_shipper_url: str | None = None


def shipper() -> _Shipper | None:
    global _shipper, _shipper_url
    url = os.environ.get("TRACE_URL")
    if not url:
        return None
    with _lock:
        if _shipper is None or _shipper_url != url:
            _shipper = _Shipper(url)
            _shipper_url = url
    return _shipper


class Tracer:
    def __init__(self, run_id: str, agent: str, trace_dir: str | None = None) -> None:
        self.run_id = run_id
        self.agent = agent
        dir_env = trace_dir or os.environ.get("TRACE_DIR")
        self.ship = shipper()
        # with a trace service, local files are optional; without one they are the only copy
        self.dir: Path | None = Path(dir_env) if dir_env else (None if self.ship else Path("traces"))
        self._step = self._last_step()

    def _path(self) -> Path | None:
        return self.dir / f"{self.run_id}.jsonl" if self.dir else None

    def _last_step(self) -> int:
        p = self._path()
        if p is None:
            return int(time.time() * 1000) % 1_000_000_000  # unique enough; ordering is by ts
        if not p.exists():
            return 0
        last = 0
        with p.open(encoding="utf-8") as f:
            for line in f:
                try:
                    last = max(last, int(json.loads(line)["step_id"]))
                except (ValueError, KeyError):
                    continue
        return last

    def record(
        self,
        kind: TraceKind,
        *,
        agent: str | None = None,
        tool: str | None = None,
        input: Any = None,
        output: Any = None,
        parent_step: int | None = None,
        **fields: Any,
    ) -> TraceRecord:
        with _lock:
            self._step += 1
            rec = TraceRecord(
                run_id=self.run_id,
                step_id=self._step,
                parent_step=parent_step,
                agent=agent or self.agent,
                kind=kind,
                tool=tool,
                input=input,
                output=output,
                ts=datetime.now(UTC),
                **fields,
            )
            line = rec.model_dump_json()
            path = self._path()
            if path is not None:
                try:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with path.open("a", encoding="utf-8") as f:
                        f.write(line + "\n")
                except OSError:
                    log.exception("could not write trace file")
        if self.ship is not None:
            self.ship.put(line)
        log.info(line)
        return rec


def read_trace(run_id: str, trace_dir: str | None = None) -> list[TraceRecord]:
    p = Path(trace_dir or os.environ.get("TRACE_DIR", "traces")) / f"{run_id}.jsonl"
    if not p.exists():
        return []
    lines = p.read_text(encoding="utf-8").splitlines()
    return [TraceRecord.model_validate_json(line) for line in lines if line.strip()]
