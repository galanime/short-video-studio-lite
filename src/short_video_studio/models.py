from __future__ import annotations

from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:12]}"


class Platform(str, Enum):
    DOUYIN = "douyin"
    XIAOHONGSHU = "xiaohongshu"


class GenerationEngine(str, Enum):
    VOLCENGINE_API = "volcengine_api"
    JIMENG_WEB = "jimeng_web"


class JobStage(str, Enum):
    QUEUED = "queued"
    BRIEFING = "briefing"
    SCRIPTING = "scripting"
    STORYBOARDING = "storyboarding"
    GENERATING_AVATAR = "generating_avatar"
    GENERATING_SHOTS = "generating_shots"
    ASSEMBLING = "assembling"
    PACKAGING = "packaging"
    REVIEW_READY = "review_ready"
    EXPORTING = "exporting"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ApprovalState(str, Enum):
    NOT_REQUIRED = "not_required"
    PENDING = "pending"
    APPROVED = "approved"


class BatchStage(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    PARTIAL = "partial"
    DONE = "done"
    FAILED = "failed"


class LicenseEdition(str, Enum):
    PRO = "pro"
    LITE = "lite"


class LicenseMode(str, Enum):
    LICENSED = "licensed"
    TRIAL = "trial"
    COMMUNITY = "community"


class BriefInput(BaseModel):
    topic: str
    requirements: str = ""
    audience: str = "small business owners who need repeatable video production"
    tone: str = "clear, practical, conversion-oriented"
    duration_seconds: int = 45
    platforms: list[Platform] = Field(default_factory=lambda: [Platform.DOUYIN, Platform.XIAOHONGSHU])
    avatar_name: str = "Studio Host"
    brand_words: list[str] = Field(default_factory=list)
    generation_engine: GenerationEngine = GenerationEngine.VOLCENGINE_API
    industry: str = "general"
    product_name: str = ""
    selling_points: list[str] = Field(default_factory=list)
    offer: str = ""
    target_customer: str = ""
    cta: str = ""
    asset_urls: list[str] = Field(default_factory=list)
    template_pack_id: str = "merchant-single-product"


class TemplatePack(BaseModel):
    id: str
    name: str
    summary: str
    hero_angle: str
    hook_formula: str
    storyboard_style: str
    cta_style: str
    target_industries: list[str] = Field(default_factory=list)
    recommended_engine: GenerationEngine = GenerationEngine.VOLCENGINE_API
    default_avatar_name: str = "Studio Host"
    default_duration_seconds: int = 45
    default_platforms: list[Platform] = Field(default_factory=lambda: [Platform.DOUYIN, Platform.XIAOHONGSHU])
    tags: list[str] = Field(default_factory=list)


class PlatformVariant(BaseModel):
    platform: Platform
    title: str
    opening_hook: str
    angle: str
    caption_style: str
    tags: list[str] = Field(default_factory=list)


class ScriptDraft(BaseModel):
    id: str = Field(default_factory=lambda: new_id("script"))
    hook: str
    angle: str
    outline: list[str] = Field(default_factory=list)
    script_lines: list[str] = Field(default_factory=list)
    call_to_action: str
    platform_variants: list[PlatformVariant] = Field(default_factory=list)
    model_logs: list[str] = Field(default_factory=list)
    template_pack_id: str | None = None


class AvatarProfile(BaseModel):
    name: str
    visual_anchor: str
    voice_style: str
    intro_style: str
    outro_style: str
    subtitle_theme: str


class ShotPlan(BaseModel):
    shot_id: str = Field(default_factory=lambda: new_id("shot"))
    title: str
    kind: str
    prompt: str
    duration_seconds: int = 5
    needs_avatar: bool = False
    preferred_engine: GenerationEngine | None = None
    fallback_engine: GenerationEngine | None = None
    source_line: str = ""
    notes: list[str] = Field(default_factory=list)


class Storyboard(BaseModel):
    id: str = Field(default_factory=lambda: new_id("board"))
    style_direction: str
    render_notes: list[str] = Field(default_factory=list)
    shots: list[ShotPlan] = Field(default_factory=list)


class GeneratedShot(BaseModel):
    shot_id: str
    provider: str
    status: str
    engine: GenerationEngine | None = None
    remote_job_id: str | None = None
    local_path: str | None = None
    prompt: str
    dry_run: bool = False
    notes: list[str] = Field(default_factory=list)


class TimelineClip(BaseModel):
    clip_id: str = Field(default_factory=lambda: new_id("clip"))
    track: str
    source_shot_id: str
    start_seconds: float
    duration_seconds: float
    transition: str
    effect: str
    caption: str


class PublishPack(BaseModel):
    cover_headline: str
    cover_subheadline: str
    douyin_title: str
    douyin_description: str
    xiaohongshu_title: str
    xiaohongshu_body: str
    tags: list[str] = Field(default_factory=list)


class JobEvent(BaseModel):
    created_at: str
    stage: JobStage
    message: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class JobMetrics(BaseModel):
    template_pack_id: str = "merchant-single-product"
    queue_created_at: str | None = None
    review_ready_at: str | None = None
    exported_at: str | None = None
    total_runtime_ms: int | None = None
    export_runtime_ms: int | None = None
    provider_attempts: dict[str, int] = Field(default_factory=dict)
    provider_successes: dict[str, int] = Field(default_factory=dict)
    provider_success_rate: float | None = None
    last_failure_reason: str | None = None


class JobRun(BaseModel):
    id: str = Field(default_factory=lambda: new_id("job"))
    status: JobStage = JobStage.QUEUED
    current_stage: JobStage = JobStage.QUEUED
    brief: BriefInput
    avatar_profile: AvatarProfile
    template_pack: TemplatePack | None = None
    variants: list[PlatformVariant] = Field(default_factory=list)
    script_draft: ScriptDraft | None = None
    storyboard: Storyboard | None = None
    generated_shots: list[GeneratedShot] = Field(default_factory=list)
    timeline: list[TimelineClip] = Field(default_factory=list)
    publish_pack: PublishPack | None = None
    provider_logs: list[str] = Field(default_factory=list)
    export_artifacts: dict[str, str | None] = Field(default_factory=dict)
    approval_state: ApprovalState = ApprovalState.PENDING
    approval_notes: str = ""
    approved_at: str | None = None
    metrics: JobMetrics = Field(default_factory=JobMetrics)
    batch_id: str | None = None
    last_error: str | None = None
    created_at: str
    updated_at: str


class ProviderHealth(BaseModel):
    provider: str
    ok: bool
    available: bool
    authenticated: bool = False
    messages: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProviderCapability(BaseModel):
    provider: str
    engine: GenerationEngine
    supported_modes: list[str] = Field(default_factory=list)
    priority: int = 100
    enabled: bool = True
    is_mock: bool = False


class VideoSubmission(BaseModel):
    job_id: str
    provider: str
    accepted: bool
    raw: dict[str, Any] = Field(default_factory=dict)


class VideoJobState(BaseModel):
    job_id: str
    provider: str
    status: str
    progress: float | None = None
    output_urls: list[str] = Field(default_factory=list)
    raw: dict[str, Any] = Field(default_factory=dict)


class ExportRequest(BaseModel):
    job_id: str
    export_label: str = "publish"


class ExportResult(BaseModel):
    job_id: str
    export_dir: str
    manifest_path: str
    mp4_path: str | None = None
    notes: list[str] = Field(default_factory=list)


class GenerateScriptRequest(BaseModel):
    brief: BriefInput
    variants: list[PlatformVariant] | None = None


class GenerateStoryboardRequest(BaseModel):
    brief: BriefInput
    script_draft: ScriptDraft


class ApproveJobRequest(BaseModel):
    approval_notes: str = ""


class BatchJobItem(BaseModel):
    item_id: str = Field(default_factory=lambda: new_id("item"))
    row_number: int
    brief: BriefInput
    job_id: str | None = None
    status: JobStage = JobStage.QUEUED
    last_error: str | None = None


class BatchJob(BaseModel):
    id: str = Field(default_factory=lambda: new_id("batch"))
    name: str
    stage: BatchStage = BatchStage.QUEUED
    template_pack_id: str = "merchant-single-product"
    created_at: str
    updated_at: str
    items: list[BatchJobItem] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class BatchImportRequest(BaseModel):
    csv_text: str
    name: str = "merchant-batch"
    generation_engine: GenerationEngine | None = None
    template_pack_id: str | None = None
    auto_enqueue: bool = True


class BatchRetryRequest(BaseModel):
    only_failed: bool = True


class LicenseStatus(BaseModel):
    edition: LicenseEdition
    mode: LicenseMode
    active: bool
    machine_fingerprint: str
    expires_at: str | None = None
    issued_to: str = "local"
    feature_flags: dict[str, bool] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)


class BenchmarkRequest(BaseModel):
    recent_limit: int = 20


class BenchmarkResult(BaseModel):
    recent_job_count: int
    average_review_ready_ms: float | None = None
    provider_success_rates: dict[str, float] = Field(default_factory=dict)
    template_pack_usage: dict[str, int] = Field(default_factory=dict)
    failed_jobs: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class StatusOverview(BaseModel):
    project_name: str
    host: str
    port: int
    live_models_enabled: bool
    output_dir: str
    ffmpeg_configured: bool
    default_generation_engine: GenerationEngine
    edition: LicenseEdition = LicenseEdition.PRO
    license: LicenseStatus | None = None
    codex: ProviderHealth
    volcengine: ProviderHealth
    jimeng_web: ProviderHealth
    recent_jobs: list[str] = Field(default_factory=list)


class SecretStatus(BaseModel):
    env_key: str
    label: str
    present: bool
    masked_value: str = ""


class SettingsSnapshot(BaseModel):
    config_path: str
    env_file_path: str
    live_models_enabled: bool
    default_generation_engine: GenerationEngine
    edition: LicenseEdition = LicenseEdition.PRO
    license: LicenseStatus | None = None
    secrets: list[SecretStatus] = Field(default_factory=list)
    codex: ProviderHealth
    volcengine: ProviderHealth
    jimeng_web: ProviderHealth


class SettingsUpdateRequest(BaseModel):
    volcengine_access_key: str | None = None
    volcengine_secret_key: str | None = None
    dashscope_api_key: str | None = None
    deepseek_api_key: str | None = None
    enable_live_models: bool | None = None
    default_generation_engine: GenerationEngine | None = None


class JimengWebBootstrapRequest(BaseModel):
    headless: bool = False
    timeout_seconds: int | None = None


class JimengWebProfileImportRequest(BaseModel):
    timeout_seconds: int | None = None
    source_user_data_dir: str | None = None
    profile_name: str | None = None


class JimengWebBootstrapResult(BaseModel):
    started: bool
    authenticated: bool
    message: str
    storage_state_path: str = ""
    health: ProviderHealth
