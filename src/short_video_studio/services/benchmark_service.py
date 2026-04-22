from __future__ import annotations

from ..models import BenchmarkResult, JobStage
from .database import Database


class BenchmarkService:
    def __init__(self, database: Database) -> None:
        self.database = database

    def run(self, recent_limit: int = 20) -> BenchmarkResult:
        jobs = self.database.list_jobs(limit=recent_limit)
        if not jobs:
            return BenchmarkResult(recent_job_count=0, notes=["No jobs available for benchmarking yet."])

        provider_attempts: dict[str, int] = {}
        provider_successes: dict[str, int] = {}
        template_pack_usage: dict[str, int] = {}
        failed_jobs: list[str] = []
        runtimes: list[int] = []

        for job in jobs:
            template_pack_id = job.metrics.template_pack_id or job.brief.template_pack_id
            template_pack_usage[template_pack_id] = template_pack_usage.get(template_pack_id, 0) + 1
            if job.current_stage == JobStage.FAILED:
                failed_jobs.append(job.id)
            if job.metrics.total_runtime_ms is not None:
                runtimes.append(job.metrics.total_runtime_ms)
            for provider, count in job.metrics.provider_attempts.items():
                provider_attempts[provider] = provider_attempts.get(provider, 0) + count
            for provider, count in job.metrics.provider_successes.items():
                provider_successes[provider] = provider_successes.get(provider, 0) + count

        provider_success_rates = {
            provider: round(provider_successes.get(provider, 0) / attempts, 4)
            for provider, attempts in provider_attempts.items()
            if attempts > 0
        }
        average_review_ready_ms = round(sum(runtimes) / len(runtimes), 2) if runtimes else None

        return BenchmarkResult(
            recent_job_count=len(jobs),
            average_review_ready_ms=average_review_ready_ms,
            provider_success_rates=provider_success_rates,
            template_pack_usage=template_pack_usage,
            failed_jobs=failed_jobs,
            notes=[
                "Benchmarks are derived from locally persisted jobs.",
                "Use this snapshot to tune template packs and provider routing.",
            ],
        )
