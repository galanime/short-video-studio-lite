from __future__ import annotations

import csv
import io
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from ..config import ProviderRoutingConfig
from ..models import (
    ApprovalState,
    AvatarProfile,
    BatchImportRequest,
    BatchJob,
    BatchJobItem,
    BatchStage,
    BenchmarkRequest,
    BriefInput,
    GeneratedShot,
    GenerationEngine,
    JobEvent,
    JobMetrics,
    JobRun,
    JobStage,
    ShotPlan,
    Storyboard,
)
from .database import Database
from .license_service import LicenseService
from .platform_service import PlatformStrategyService
from .providers.base import ProviderError, ProviderTimeoutError, ProviderUnavailableError, VideoProvider
from .render_service import RenderService
from .script_service import ScriptService
from .storyboard_service import StoryboardService

READY_TO_EXPORT_STAGES = {JobStage.REVIEW_READY, JobStage.DONE}
REMOTE_SUCCESS_STATES = {"succeeded", "success", "completed", "done", "finished"}
REMOTE_FAILURE_STATES = {"failed", "error", "cancelled", "canceled", "timeout"}


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def build_avatar_profile(brief: BriefInput) -> AvatarProfile:
    return AvatarProfile(
        name=brief.avatar_name,
        visual_anchor="clean merchant host setup with product-first framing",
        voice_style="confident, concise, sales-assist tone",
        intro_style="lead with the strongest buyer reason",
        outro_style="close on offer and CTA",
        subtitle_theme="merchant-highlight-pro",
    )


@dataclass
class PipelineService:
    database: Database
    platform_service: PlatformStrategyService
    script_service: ScriptService
    storyboard_service: StoryboardService
    render_service: RenderService
    volcengine_provider: VideoProvider
    jimeng_web_provider: VideoProvider
    provider_routing: ProviderRoutingConfig | None = None
    license_service: LicenseService | None = None

    def __post_init__(self) -> None:
        self.provider_routing = self.provider_routing or ProviderRoutingConfig()

    def create_job(self, brief: BriefInput, *, batch_id: str | None = None) -> JobRun:
        now = utc_now()
        normalized_brief, template_pack = self.platform_service.normalize_brief(brief)
        avatar = build_avatar_profile(normalized_brief)
        approval_state = ApprovalState.NOT_REQUIRED
        if self.license_service and self.license_service.feature_enabled("approval_flow"):
            approval_state = ApprovalState.PENDING
        job = JobRun(
            brief=normalized_brief,
            avatar_profile=avatar,
            template_pack=template_pack,
            variants=self.platform_service.expand_brief(normalized_brief),
            approval_state=approval_state,
            metrics=JobMetrics(template_pack_id=template_pack.id, queue_created_at=now),
            batch_id=batch_id,
            created_at=now,
            updated_at=now,
        )
        self.database.append_event(
            job.id,
            JobEvent(
                created_at=now,
                stage=JobStage.QUEUED,
                message="Job created and waiting for background execution.",
                metadata={"template_pack_id": template_pack.id, "batch_id": batch_id},
            ),
        )
        self.database.save_job(job)
        return job

    def process_job(self, job_id: str) -> JobRun:
        job = self.get_job(job_id)
        if job.current_stage in {JobStage.REVIEW_READY, JobStage.DONE, JobStage.CANCELLED}:
            return job

        try:
            job.last_error = None
            self.database.save_job(job)

            self._ensure_engine_prerequisites(job)
            self._advance(job, JobStage.BRIEFING, "Brief accepted and normalized for merchant workflow.")
            if not job.variants:
                job.variants = self.platform_service.expand_brief(job.brief)
                self.database.save_job(job)

            self._advance(job, JobStage.SCRIPTING, "Generating platform variants and script draft.")
            job.script_draft = self.script_service.generate(job.brief, job.variants)
            job.provider_logs.extend(job.script_draft.model_logs)
            self.database.save_job(job)

            self._advance(job, JobStage.STORYBOARDING, "Building merchant storyboard and shot plan.")
            job.storyboard = self.storyboard_service.generate(job.script_draft, job.avatar_profile)
            self.database.save_job(job)

            self._ensure_storyboard_prerequisites(job)
            self._advance(job, JobStage.GENERATING_AVATAR, "Submitting video generation jobs.")
            job.generated_shots = self._generate_storyboard(job, job.storyboard)
            self.database.save_job(job)

            self._advance(job, JobStage.GENERATING_SHOTS, "Waiting for local assets or mock assets.")
            self._wait_for_real_shots(job)
            return self._complete_post_generation(job)
        except Exception as exc:
            return self._mark_failed(job, f"job_failed:{exc}")

    def run_job(self, brief: BriefInput) -> JobRun:
        job = self.create_job(brief)
        return self.process_job(job.id)

    def export_job(self, job_id: str, label: str) -> dict[str, object]:
        job = self.get_job(job_id)
        self.refresh_job(job_id)
        job = self.get_job(job_id)
        if job.current_stage not in READY_TO_EXPORT_STAGES:
            message = "job_not_ready"
            job.last_error = message
            self.database.save_job(job)
            raise ValueError(message)
        if job.approval_state == ApprovalState.PENDING:
            raise ValueError("approval_required")

        export_started = time.monotonic()
        self._advance(job, JobStage.EXPORTING, "Exporting manifest, publish pack, and final assets.")
        try:
            result = self.render_service.export(job, label)
        except ValueError as exc:
            failed = self._mark_failed(job, f"export_failed:{exc}")
            raise ValueError(failed.last_error or str(exc)) from exc

        job.export_artifacts = {
            "export_dir": result.export_dir,
            "manifest_path": result.manifest_path,
            "mp4_path": result.mp4_path,
        }
        job.metrics.exported_at = utc_now()
        job.metrics.export_runtime_ms = int((time.monotonic() - export_started) * 1000)
        self._advance(job, JobStage.DONE, "Export finished.")
        self.database.save_job(job)
        return result.model_dump(mode="json")

    def approve_job(self, job_id: str, approval_notes: str = "") -> JobRun:
        job = self.get_job(job_id)
        if job.approval_state == ApprovalState.NOT_REQUIRED:
            return job
        job.approval_state = ApprovalState.APPROVED
        job.approval_notes = approval_notes
        job.approved_at = utc_now()
        self.database.append_event(
            job.id,
            JobEvent(
                created_at=job.approved_at,
                stage=job.current_stage,
                message="Job approved for export.",
                metadata={"approval_notes": approval_notes},
            ),
        )
        self.database.save_job(job)
        return job

    def import_batch(self, payload: BatchImportRequest) -> BatchJob:
        if self.license_service:
            self.license_service.assert_feature("batch_jobs")
        now = utc_now()
        rows = list(csv.DictReader(io.StringIO(payload.csv_text.strip())))
        if not rows:
            raise ValueError("batch_csv_empty")
        batch = BatchJob(
            name=payload.name,
            stage=BatchStage.QUEUED,
            template_pack_id=payload.template_pack_id or "merchant-single-product",
            created_at=now,
            updated_at=now,
        )
        items: list[BatchJobItem] = []
        for index, row in enumerate(rows, start=1):
            brief = self._brief_from_batch_row(row, payload.template_pack_id, payload.generation_engine)
            job = self.create_job(brief, batch_id=batch.id)
            items.append(BatchJobItem(row_number=index, brief=brief, job_id=job.id, status=job.current_stage))
        batch.items = items
        batch.notes.append(f"Imported {len(items)} rows from CSV.")
        self.database.save_batch(batch)
        return batch

    def retry_batch(self, batch_id: str, *, only_failed: bool = True) -> BatchJob:
        batch = self.get_batch(batch_id)
        refreshed_items: list[BatchJobItem] = []
        for item in batch.items:
            should_retry = not only_failed or item.status == JobStage.FAILED
            if should_retry:
                job = self.create_job(item.brief, batch_id=batch.id)
                item.job_id = job.id
                item.status = job.current_stage
                item.last_error = None
            refreshed_items.append(item)
        batch.items = refreshed_items
        batch.updated_at = utc_now()
        batch.notes.append("Retry batch requested.")
        self.database.save_batch(batch)
        return batch

    def list_batches(self) -> list[BatchJob]:
        return self.database.list_batches()

    def get_batch(self, batch_id: str) -> BatchJob:
        batch = self.database.get_batch(batch_id)
        if not batch:
            raise KeyError(batch_id)
        return batch

    def cancel_job(self, job_id: str) -> JobRun:
        job = self.get_job(job_id)
        self._advance(job, JobStage.CANCELLED, "Job cancelled.")
        self.database.save_job(job)
        return job

    def get_job(self, job_id: str) -> JobRun:
        job = self.database.get_job(job_id)
        if not job:
            raise KeyError(job_id)
        return job

    def refresh_job(self, job_id: str) -> JobRun:
        job = self.get_job(job_id)
        if job.current_stage in {JobStage.REVIEW_READY, JobStage.DONE, JobStage.CANCELLED, JobStage.FAILED}:
            return job
        if job.current_stage != JobStage.GENERATING_SHOTS:
            return job
        try:
            if self._poll_remote_shots_once(job):
                return self._complete_post_generation(job)
            return job
        except Exception as exc:
            return self._mark_failed(job, f"refresh_failed:{exc}")

    def _generate_storyboard(self, job: JobRun, storyboard: Storyboard) -> list[GeneratedShot]:
        results: list[GeneratedShot] = []
        for shot in storyboard.shots:
            results.append(self._submit_shot(job, shot))
        return results

    def _submit_shot(self, job: JobRun, shot: ShotPlan) -> GeneratedShot:
        last_error: Exception | None = None
        for provider, engine in self._candidate_providers(job, shot):
            self._record_provider_attempt(job, provider.provider_name, False)
            try:
                submission = provider.submit(prompt=shot.prompt, mode=shot.kind, assets=job.brief.asset_urls)
                self._record_provider_attempt(job, provider.provider_name, True)
                is_mock = bool(provider.doctor().metadata.get("mock"))
                engine_value = engine.value if isinstance(engine, GenerationEngine) else str(engine)
                job.provider_logs.append(f"{shot.shot_id}: {engine_value} accepted {submission.job_id}")
                generated = GeneratedShot(
                    shot_id=shot.shot_id,
                    provider=submission.provider,
                    status="done" if is_mock else "submitted",
                    engine=engine,
                    remote_job_id=None if is_mock else submission.job_id,
                    local_path=submission.raw.get("mock_path") if is_mock else None,
                    prompt=shot.prompt,
                    dry_run=is_mock,
                    notes=[f"engine:{engine_value}", *shot.notes],
                )
                if is_mock:
                    generated.notes.append("mock-provider")
                return generated
            except ProviderError as exc:
                last_error = exc
                job.provider_logs.append(f"{shot.shot_id}: {provider.provider_name} failed -> {exc}")
                continue
        raise last_error or ProviderUnavailableError(f"no_provider_available_for:{shot.shot_id}")

    def _candidate_providers(self, job: JobRun, shot: ShotPlan) -> list[tuple[VideoProvider, GenerationEngine]]:
        route_rule = self.provider_routing.avatar if shot.needs_avatar else self.provider_routing.broll
        engines: list[GenerationEngine] = []
        if shot.needs_avatar:
            if shot.preferred_engine:
                engines.append(shot.preferred_engine)
        else:
            engines.append(job.brief.generation_engine)
            if shot.preferred_engine:
                engines.append(shot.preferred_engine)
        engines.extend(route_rule.primary)
        if shot.fallback_engine:
            engines.append(shot.fallback_engine)
        engines.extend(route_rule.fallback)
        if not shot.needs_avatar:
            engines.extend([GenerationEngine.VOLCENGINE_API, GenerationEngine.JIMENG_WEB])

        unique_engines: list[GenerationEngine] = []
        for engine in engines:
            if engine not in unique_engines:
                unique_engines.append(engine)

        candidates: list[tuple[VideoProvider, GenerationEngine]] = []
        for engine in unique_engines:
            provider = self._provider_from_engine(engine)
            health = provider.doctor()
            is_mock = bool(health.metadata.get("mock"))
            if is_mock or (health.available and health.authenticated):
                candidates.append((provider, engine))
        if not candidates:
            if shot.needs_avatar:
                raise ProviderUnavailableError("即梦 Web is required for avatar shots and is not ready")
            raise ProviderUnavailableError(f"no_ready_provider_for:{shot.kind}")
        return candidates

    def _provider_from_engine(self, engine: GenerationEngine) -> VideoProvider:
        if engine == GenerationEngine.JIMENG_WEB:
            return self.jimeng_web_provider
        return self.volcengine_provider

    def _wait_for_real_shots(self, job: JobRun) -> None:
        deadline = time.monotonic() + self._queue_timeout_seconds(job)
        while True:
            if self._poll_remote_shots_once(job):
                return
            if time.monotonic() >= deadline:
                raise ProviderTimeoutError("shot_generation_timeout")
            time.sleep(1)

    def _poll_remote_shots_once(self, job: JobRun) -> bool:
        updated = False
        for shot in job.generated_shots:
            if self._shot_ready_for_review(shot):
                if shot.status != "done":
                    shot.status = "done"
                    updated = True
                continue
            if not shot.remote_job_id:
                raise ProviderUnavailableError(f"missing_remote_job_id:{shot.shot_id}")

            provider = self._provider_from_generated_shot(shot)
            state = provider.poll(shot.remote_job_id)
            state_name = (state.status or "").lower()
            shot.status = state_name or shot.status
            shot.notes.append(f"polled:{state_name or 'unknown'}")
            updated = True

            if state_name in REMOTE_FAILURE_STATES:
                raise ProviderUnavailableError(f"remote_generation_failed:{shot.shot_id}:{state.status}")
            if state_name not in REMOTE_SUCCESS_STATES:
                continue

            normalized = provider.normalize(provider.download(shot.remote_job_id))
            local_path = self._extract_real_media_path(normalized)
            if not local_path:
                raise ProviderUnavailableError(f"download_missing_mp4:{shot.shot_id}")
            shot.local_path = local_path
            shot.status = "done"
            shot.notes.append(f"downloaded:{local_path}")
            job.provider_logs.append(f"{shot.shot_id}: {shot.provider} downloaded -> {local_path}")

        if updated:
            job.updated_at = utc_now()
            self.database.save_job(job)
        return bool(job.generated_shots) and all(self._shot_ready_for_review(shot) for shot in job.generated_shots)

    def _provider_from_generated_shot(self, shot: GeneratedShot) -> VideoProvider:
        if shot.engine == GenerationEngine.JIMENG_WEB or "jimeng" in shot.provider:
            return self.jimeng_web_provider
        return self.volcengine_provider

    def _complete_post_generation(self, job: JobRun) -> JobRun:
        if not job.generated_shots or not all(self._shot_ready_for_review(shot) for shot in job.generated_shots):
            raise ValueError("not_all_shots_ready")

        self._advance(job, JobStage.ASSEMBLING, "Building timeline from available shots.")
        job.timeline = self.render_service.build_timeline(job)
        self.database.save_job(job)

        self._advance(job, JobStage.PACKAGING, "Generating publish pack and release copy.")
        if not job.script_draft:
            raise ValueError("missing_script_draft")
        job.publish_pack = self.platform_service.build_publish_pack(job.brief, job.variants, job.script_draft)
        self.database.save_job(job)

        self._finalize_metrics(job)
        self._advance(job, JobStage.REVIEW_READY, "Assets are ready for human review and approval.")
        self.database.save_job(job)
        return job

    def _advance(self, job: JobRun, stage: JobStage, message: str) -> None:
        timestamp = utc_now()
        job.status = stage
        job.current_stage = stage
        job.updated_at = timestamp
        self.database.append_event(job.id, JobEvent(created_at=timestamp, stage=stage, message=message))
        self.database.save_job(job)

    def _mark_failed(self, job: JobRun, message: str) -> JobRun:
        timestamp = utc_now()
        job.status = JobStage.FAILED
        job.current_stage = JobStage.FAILED
        job.last_error = message
        job.metrics.last_failure_reason = message
        job.updated_at = timestamp
        self.database.append_event(
            job.id,
            JobEvent(
                created_at=timestamp,
                stage=JobStage.FAILED,
                message=message,
                metadata={"last_error": message},
            ),
        )
        self.database.save_job(job)
        return job

    def _extract_real_media_path(self, normalized: dict[str, object]) -> str | None:
        paths = normalized.get("paths") if isinstance(normalized, dict) else None
        if not isinstance(paths, list):
            return None
        for path_value in paths:
            if not isinstance(path_value, str):
                continue
            candidate = Path(path_value)
            if candidate.exists() and candidate.suffix.lower() == ".mp4":
                return str(candidate)
        return None

    def _shot_ready_for_review(self, shot: GeneratedShot) -> bool:
        if shot.dry_run:
            return True
        if not shot.local_path:
            return False
        candidate = Path(shot.local_path)
        return candidate.exists() and candidate.suffix.lower() == ".mp4"

    def _queue_timeout_seconds(self, job: JobRun) -> int:
        if job.brief.generation_engine == GenerationEngine.JIMENG_WEB:
            timeout = getattr(getattr(self.jimeng_web_provider, "config", None), "queue_timeout_seconds", 900)
        else:
            timeout = getattr(getattr(self.volcengine_provider, "config", None), "queue_timeout_seconds", 900)
        return max(int(timeout), 30)

    def _ensure_engine_prerequisites(self, job: JobRun) -> None:
        provider_labels = {
            GenerationEngine.VOLCENGINE_API: "火山引擎",
            GenerationEngine.JIMENG_WEB: "即梦 Web",
        }
        for provider, engine in {
            GenerationEngine.VOLCENGINE_API: self.volcengine_provider,
            GenerationEngine.JIMENG_WEB: self.jimeng_web_provider,
        }.items():
            health = engine.doctor()
            if health.metadata.get("mock"):
                continue
            if provider == job.brief.generation_engine and not health.available:
                raise ProviderUnavailableError(f"{provider_labels[provider]} provider unavailable")
            if provider == job.brief.generation_engine and not health.authenticated:
                raise ProviderUnavailableError(f"{provider_labels[provider]} not authenticated")

    def _ensure_storyboard_prerequisites(self, job: JobRun) -> None:
        if not job.storyboard:
            return
        for shot in job.storyboard.shots:
            self._candidate_providers(job, shot)

    def _record_provider_attempt(self, job: JobRun, provider_name: str, success: bool) -> None:
        current_attempts = job.metrics.provider_attempts.get(provider_name, 0)
        if not success:
            job.metrics.provider_attempts[provider_name] = current_attempts + 1
            return
        current_successes = job.metrics.provider_successes.get(provider_name, 0)
        job.metrics.provider_successes[provider_name] = current_successes + 1

    def _finalize_metrics(self, job: JobRun) -> None:
        review_ready_at = utc_now()
        job.metrics.review_ready_at = review_ready_at
        started_at = self._parse_iso(job.metrics.queue_created_at) or self._parse_iso(job.created_at)
        ready_at = self._parse_iso(review_ready_at)
        if started_at and ready_at:
            job.metrics.total_runtime_ms = int((ready_at - started_at).total_seconds() * 1000)
        total_attempts = sum(job.metrics.provider_attempts.values())
        total_successes = sum(job.metrics.provider_successes.values())
        if total_attempts:
            job.metrics.provider_success_rate = round(total_successes / total_attempts, 4)

    def _parse_iso(self, raw: str | None) -> datetime | None:
        if not raw:
            return None
        try:
            return datetime.fromisoformat(raw)
        except ValueError:
            return None

    def _brief_from_batch_row(
        self,
        row: dict[str, str],
        default_template_pack_id: str | None,
        default_generation_engine: GenerationEngine | None,
    ) -> BriefInput:
        selling_points = self._split_multi_value(row.get("selling_points", ""))
        asset_urls = self._split_multi_value(row.get("asset_urls", ""))
        brand_words = self._split_multi_value(row.get("brand_words", ""))
        topic = row.get("topic") or row.get("product_name") or "merchant-video"
        return BriefInput(
            topic=topic,
            requirements=row.get("requirements", ""),
            audience=row.get("audience", "") or row.get("target_customer", "") or "small business buyers",
            tone=row.get("tone", "") or "clear, practical, conversion-oriented",
            duration_seconds=int(row.get("duration_seconds") or 45),
            avatar_name=row.get("avatar_name", "") or "Studio Host",
            brand_words=brand_words,
            generation_engine=GenerationEngine(row.get("generation_engine") or (default_generation_engine or GenerationEngine.VOLCENGINE_API).value),
            industry=row.get("industry", "") or "general",
            product_name=row.get("product_name", "") or topic,
            selling_points=selling_points,
            offer=row.get("offer", ""),
            target_customer=row.get("target_customer", "") or row.get("audience", ""),
            cta=row.get("cta", ""),
            asset_urls=asset_urls,
            template_pack_id=row.get("template_pack_id") or default_template_pack_id or "merchant-single-product",
        )

    def _split_multi_value(self, raw: str) -> list[str]:
        values = [item.strip() for chunk in raw.split("|") for item in chunk.split(";")]
        return [item for item in values if item]
