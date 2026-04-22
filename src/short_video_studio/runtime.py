from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .config import DEFAULT_CONFIG_PATH, AppConfig, load_config
from .models import StatusOverview
from .services.benchmark_service import BenchmarkService
from .services.database import Database
from .services.job_runner import BackgroundJobRunner
from .services.license_service import LicenseService
from .services.pipeline_service import PipelineService
from .services.platform_service import PlatformStrategyService
from .services.providers.codex_exec import CodexExecProvider
from .services.providers.jimeng_web import JimengWebAutomationProvider
from .services.providers.mock_video import MockVideoProvider
from .services.providers.model_router import ScriptModelRouter
from .services.providers.volcengine_api import VolcengineVideoProvider
from .services.render_service import RenderService
from .services.script_service import ScriptService
from .services.settings_service import SettingsService
from .services.storyboard_service import StoryboardService


@dataclass
class AppRuntime:
    config_path: Path
    config: AppConfig
    database: Database
    license_service: LicenseService
    benchmark_service: BenchmarkService
    platform_service: PlatformStrategyService
    script_service: ScriptService
    storyboard_service: StoryboardService
    render_service: RenderService
    codex_provider: CodexExecProvider
    volcengine_provider: VolcengineVideoProvider | MockVideoProvider
    jimeng_web_provider: JimengWebAutomationProvider | MockVideoProvider
    settings_service: SettingsService
    pipeline_service: PipelineService
    job_runner: BackgroundJobRunner

    def overview(self) -> StatusOverview:
        recent_jobs = [job.id for job in self.database.list_jobs(limit=6)]
        license_status = self.license_service.status()
        return StatusOverview(
            project_name="short-video-studio",
            host=self.config.app.host,
            port=self.config.app.port,
            live_models_enabled=self.config.app.enable_live_models,
            output_dir=str(self.config.output_dir),
            ffmpeg_configured=bool(self.render_service._resolve_ffmpeg()),
            default_generation_engine=self.config.app.default_generation_engine,
            edition=self.config.license.edition,
            license=license_status,
            codex=self.codex_provider.doctor(),
            volcengine=self.volcengine_provider.doctor(),
            jimeng_web=self.jimeng_web_provider.doctor(),
            recent_jobs=recent_jobs,
        )


def build_runtime(config_path: str | Path | None = None, recover_incomplete_jobs: bool = False) -> AppRuntime:
    resolved = Path(config_path).resolve() if config_path else DEFAULT_CONFIG_PATH
    env_root = resolved.parent.parent if resolved.parent.name == "config" else resolved.parent
    env_file_path = env_root / ".env.local"
    settings_service = SettingsService(config_path=resolved, env_file_path=env_file_path)
    settings_service.load_env_file()
    config = load_config(resolved)
    database = Database(config.database_path)
    license_service = LicenseService(config.license)
    benchmark_service = BenchmarkService(database)
    codex_provider = CodexExecProvider(config.providers.codex_exec, config.output_dir)
    router = ScriptModelRouter(
        config.script_model_routing,
        enable_live_models=config.app.enable_live_models,
        codex_provider=codex_provider,
    )
    platform_service = PlatformStrategyService()
    script_service = ScriptService(router)
    storyboard_service = StoryboardService()
    render_service = RenderService(config.output_dir, config.ffmpeg_path)

    if license_service.feature_enabled("real_providers"):
        volcengine_provider = VolcengineVideoProvider(config.providers.volcengine_api, config.output_dir)
        jimeng_web_provider = JimengWebAutomationProvider(config.providers.jimeng_web, config.output_dir)
    else:
        volcengine_provider = MockVideoProvider(config.output_dir, "mock_volcengine_api", "Volcengine")
        jimeng_web_provider = MockVideoProvider(config.output_dir, "mock_jimeng_web", "JiMeng Web")

    pipeline_service = PipelineService(
        database=database,
        platform_service=platform_service,
        script_service=script_service,
        storyboard_service=storyboard_service,
        render_service=render_service,
        volcengine_provider=volcengine_provider,
        jimeng_web_provider=jimeng_web_provider,
        provider_routing=config.provider_routing,
        license_service=license_service,
    )
    job_runner = BackgroundJobRunner(
        pipeline_service=pipeline_service,
        database=database,
        recover_incomplete_jobs=recover_incomplete_jobs,
    )
    return AppRuntime(
        config_path=resolved,
        config=config,
        database=database,
        license_service=license_service,
        benchmark_service=benchmark_service,
        platform_service=platform_service,
        script_service=script_service,
        storyboard_service=storyboard_service,
        render_service=render_service,
        codex_provider=codex_provider,
        volcengine_provider=volcengine_provider,
        jimeng_web_provider=jimeng_web_provider,
        settings_service=settings_service,
        pipeline_service=pipeline_service,
        job_runner=job_runner,
    )
