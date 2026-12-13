"""Real-time job progress tracker supporting SSE streaming and disk state persistence."""

import asyncio
import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, List, Optional

from app.core.logging import logger


@dataclass
class JobProgressState:
    """Live telemetry state for a PDF processing job."""

    job_id: str
    stage: str = "Validating"
    processed_pages: int = 0
    total_pages: int = 0
    percent: float = 0.0
    started_at: float = field(default_factory=time.perf_counter)
    elapsed_seconds: float = 0.0
    eta_seconds: Optional[float] = None
    preview_ready: bool = False
    preview_url: Optional[str] = None
    result_ready: bool = False
    error: Optional[str] = None
    active_workers: int = 1
    metrics: Dict[str, Any] = field(default_factory=dict)

    def to_payload(self) -> Dict[str, Any]:
        """Serialize progress snapshot for SSE / polling clients."""
        self.elapsed_seconds = round(max(0.0, time.perf_counter() - self.started_at), 2)
        if self.processed_pages > 0 and self.total_pages > self.processed_pages and self.elapsed_seconds > 0.1:
            rate = self.processed_pages / self.elapsed_seconds
            if rate > 0:
                self.eta_seconds = round((self.total_pages - self.processed_pages) / rate, 1)
        elif self.result_ready:
            self.eta_seconds = 0.0
        data = asdict(self)
        data.pop("started_at", None)
        return data


class JobProgressTracker:
    """In-memory pub/sub progress tracker with disk JSON checkpoint fallback."""

    def __init__(self) -> None:
        self._jobs: Dict[str, JobProgressState] = {}
        self._subscribers: Dict[str, List[asyncio.Queue]] = {}

    def init_job(
        self,
        job_id: str,
        total_pages: int = 0,
        stage: str = "Validating",
        active_workers: int = 1,
    ) -> JobProgressState:
        """Create and register a new tracked job."""
        state = JobProgressState(
            job_id=job_id,
            stage=stage,
            total_pages=total_pages,
            started_at=time.perf_counter(),
            active_workers=active_workers,
        )
        self._jobs[job_id] = state
        return state

    def get_state(self, job_id: str) -> Optional[JobProgressState]:
        """Return live state if present."""
        return self._jobs.get(job_id)

    def update(
        self,
        job_id: str,
        *,
        stage: Optional[str] = None,
        processed_pages: Optional[int] = None,
        total_pages: Optional[int] = None,
        percent: Optional[float] = None,
        preview_ready: Optional[bool] = None,
        preview_url: Optional[str] = None,
        result_ready: Optional[bool] = None,
        error: Optional[str] = None,
        metrics: Optional[Dict[str, Any]] = None,
        job_dir: Optional[Path] = None,
    ) -> Optional[Dict[str, Any]]:
        """Update job state, push to active SSE subscribers, and checkpoint if terminal."""
        state = self._jobs.get(job_id)
        if state is None:
            state = self.init_job(job_id)

        if stage is not None:
            state.stage = stage
        if total_pages is not None:
            state.total_pages = max(0, total_pages)
        if processed_pages is not None:
            state.processed_pages = max(0, processed_pages)
        if percent is not None:
            state.percent = round(min(100.0, max(0.0, percent)), 1)
        if preview_ready is not None:
            state.preview_ready = preview_ready
        if preview_url is not None:
            state.preview_url = preview_url
        if result_ready is not None:
            state.result_ready = result_ready
        if error is not None:
            state.error = error
        if metrics is not None:
            state.metrics.update(metrics)

        payload = state.to_payload()

        if job_dir is not None and (result_ready or error or preview_ready):
            try:
                (job_dir / "progress.json").write_text(json.dumps(payload), encoding="utf-8")
            except Exception:
                pass

        for q in list(self._subscribers.get(job_id, [])):
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass

        return payload

    async def stream_events(self, job_id: str, job_dir: Optional[Path] = None) -> AsyncGenerator[str, None]:
        """Async generator yielding SSE data frames until job completes or fails."""
        q: asyncio.Queue = asyncio.Queue(maxsize=64)
        self._subscribers.setdefault(job_id, []).append(q)
        try:
            # Emit current snapshot immediately
            state = self._jobs.get(job_id)
            if state is not None:
                snap = state.to_payload()
                yield f"data: {json.dumps(snap)}\n\n"
                if snap.get("result_ready") or snap.get("error"):
                    return
            elif job_dir and (job_dir / "progress.json").exists():
                try:
                    disk_snap = json.loads((job_dir / "progress.json").read_text(encoding="utf-8"))
                    yield f"data: {json.dumps(disk_snap)}\n\n"
                    if disk_snap.get("result_ready") or disk_snap.get("error"):
                        return
                except Exception:
                    pass

            while True:
                try:
                    payload = await asyncio.wait_for(q.get(), timeout=15.0)
                    yield f"data: {json.dumps(payload)}\n\n"
                    if payload.get("result_ready") or payload.get("error"):
                        return
                except asyncio.TimeoutError:
                    # Send SSE keep-alive comment + latest state snapshot
                    cur = self._jobs.get(job_id)
                    if cur:
                        snap = cur.to_payload()
                        yield f"data: {json.dumps(snap)}\n\n"
                        if snap.get("result_ready") or snap.get("error"):
                            return
                    else:
                        yield ": keep-alive\n\n"
        except asyncio.CancelledError:
            logger.debug("SSE client disconnected for job %s", job_id)
            raise
        finally:
            subs = self._subscribers.get(job_id, [])
            if q in subs:
                subs.remove(q)
            if not subs and job_id in self._subscribers:
                self._subscribers.pop(job_id, None)


job_progress_tracker = JobProgressTracker()
