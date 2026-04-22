from __future__ import annotations

from threading import Lock, Thread

from ..models import JobEvent, JobStage
from .database import Database
from .pipeline_service import PipelineService, utc_now


TERMINAL_STAGES = {
    JobStage.REVIEW_READY,
    JobStage.DONE,
    JobStage.FAILED,
    JobStage.CANCELLED,
}


class BackgroundJobRunner:
    def __init__(self, pipeline_service: PipelineService, database: Database, recover_incomplete_jobs: bool = False) -> None:
        self.pipeline_service = pipeline_service
        self.database = database
        self._lock = Lock()
        self._active_job_ids: set[str] = set()
        if recover_incomplete_jobs:
            self._mark_interrupted_jobs()

    def enqueue(self, job_id: str) -> None:
        with self._lock:
            if job_id in self._active_job_ids:
                return
            self._active_job_ids.add(job_id)
        Thread(target=self._run_job, args=(job_id,), daemon=True).start()

    def is_active(self, job_id: str) -> bool:
        with self._lock:
            return job_id in self._active_job_ids

    def _run_job(self, job_id: str) -> None:
        try:
            self.pipeline_service.process_job(job_id)
        finally:
            with self._lock:
                self._active_job_ids.discard(job_id)

    def _mark_interrupted_jobs(self) -> None:
        for job in self.database.list_jobs(limit=None):
            if job.current_stage in TERMINAL_STAGES:
                continue
            job.status = JobStage.FAILED
            job.current_stage = JobStage.FAILED
            job.last_error = "应用重启或服务中断，后台任务已停止，请重新发起任务。"
            job.updated_at = utc_now()
            self.database.append_event(
                job.id,
                JobEvent(
                    created_at=job.updated_at,
                    stage=JobStage.FAILED,
                    message="后台任务在应用重启前中断，已标记为失败。",
                    metadata={"reason": "interrupted_on_restart"},
                ),
            )
            self.database.save_job(job)
