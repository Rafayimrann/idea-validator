"""Trace writer, the seed of M13. Every step, tool call and model call appends one TraceRecord
line to $TRACE_DIR/<run_id>.jsonl and also logs it to stdout. Inputs and outputs are stored in full
so a run can be replayed later from recorded tool results (Guide §7)."""

import json
import logging
import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from contracts import TraceKind, TraceRecord

log = logging.getLogger("trace")
_lock = threading.Lock()


class Tracer:
    def __init__(self, run_id: str, agent: str, trace_dir: str | None = None) -> None:
        self.run_id = run_id
        self.agent = agent
        self.dir = Path(trace_dir or os.environ.get("TRACE_DIR", "traces"))
        self._step = self._last_step()

    def _path(self) -> Path:
        return self.dir / f"{self.run_id}.jsonl"

    def _last_step(self) -> int:
        p = self._path()
        if not p.exists():
            return 0
        last = 0
        with p.open() as f:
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
            try:
                self.dir.mkdir(parents=True, exist_ok=True)
                with self._path().open("a") as f:
                    f.write(line + "\n")
            except OSError:
                log.exception("could not write trace file")
        log.info(line)
        return rec


def read_trace(run_id: str, trace_dir: str | None = None) -> list[TraceRecord]:
    p = Path(trace_dir or os.environ.get("TRACE_DIR", "traces")) / f"{run_id}.jsonl"
    if not p.exists():
        return []
    return [TraceRecord.model_validate_json(line) for line in p.read_text().splitlines() if line.strip()]
