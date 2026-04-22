from __future__ import annotations

from pathlib import Path

from short_video_studio.config import ScriptModelRoutingConfig
from short_video_studio.models import BriefInput, GenerationEngine, ProviderHealth, VideoJobState, VideoSubmission
from short_video_studio.services.database import Database
from short_video_studio.services.pipeline_service import PipelineService
from short_video_studio.services.platform_service import PlatformStrategyService
from short_video_studio.services.providers.base import ProviderUnavailableError, VideoProvider
from short_video_studio.services.providers.model_router import ScriptModelRouter
from short_video_studio.services.providers.shell_runner import CompletedCommand
from short_video_studio.services.render_service import RenderService
from short_video_studio.services.script_service import ScriptService
from short_video_studio.services.storyboard_service import StoryboardService


class FakeShellRunner:
    def run(
        self,
        command: list[str],
        timeout_seconds: int = 60,
        env: object | None = None,
        stdin_text: str | None = None,
    ) -> CompletedCommand:
        output_path = Path(command[-1])
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"fake-mp4-binary")
        return CompletedCommand(code=0, stdout="ok", stderr="", duration_ms=1)


class RecordingProvider(VideoProvider):
    def __init__(
        self,
        name: str,
        *,
        available: bool = True,
        authenticated: bool = True,
        media_path: Path | None = None,
        pending_polls: int = 0,
    ) -> None:
        self.provider_name = name
        self.available = available
        self.authenticated = authenticated
        self.media_path = media_path
        self.pending_polls = pending_polls
        self.calls: list[str] = []

    def doctor(self) -> ProviderHealth:
        return ProviderHealth(
            provider=self.provider_name,
            ok=self.available and self.authenticated,
            available=self.available,
            authenticated=self.authenticated,
            messages=[f"{self.provider_name} doctor"],
        )

    def submit(self, prompt: str, mode: str, assets: list[str]) -> VideoSubmission:
        self.calls.append(f"submit:{mode}")
        if not self.available or not self.authenticated:
            raise ProviderUnavailableError(f"{self.provider_name} unavailable")
        return VideoSubmission(
            job_id=f"{self.provider_name}-job-{len(self.calls)}",
            provider=self.provider_name,
            accepted=True,
            raw={},
        )

    def poll(self, job_id: str) -> VideoJobState:
        self.calls.append(f"poll:{job_id}")
        if not self.available or not self.authenticated:
            raise ProviderUnavailableError(f"{self.provider_name} unavailable")
        if self.pending_polls > 0:
            self.pending_polls -= 1
            return VideoJobState(job_id=job_id, provider=self.provider_name, status="processing")
        return VideoJobState(job_id=job_id, provider=self.provider_name, status="done")

    def download(self, job_id: str) -> dict[str, object]:
        self.calls.append(f"download:{job_id}")
        return {"paths": [str(self.media_path)]} if self.media_path else {}

    def cancel(self, job_id: str) -> None:
        return None

    def normalize(self, result: dict[str, object]) -> dict[str, object]:
        return {"paths": result.get("paths", [])}


class ExplodingScriptService:
    def generate(self, brief: BriefInput, variants: list[object]) -> object:
        raise RuntimeError("script exploded")


def make_pipeline(
    tmp_path: Path,
    *,
    volcengine_available: bool = True,
    volcengine_authenticated: bool = True,
    jimeng_available: bool = True,
    jimeng_authenticated: bool = True,
    pending_polls: int = 0,
) -> tuple[PipelineService, RecordingProvider, RecordingProvider]:
    database = Database(tmp_path / "app.db")
    router = ScriptModelRouter(ScriptModelRoutingConfig(), enable_live_models=False)
    media_path = tmp_path / "provider-output.mp4"
    media_path.write_bytes(b"fake-shot")
    fake_ffmpeg = tmp_path / "ffmpeg.exe"
    fake_ffmpeg.write_bytes(b"fake-binary")
    volcengine = RecordingProvider(
        "volcengine_api",
        available=volcengine_available,
        authenticated=volcengine_authenticated,
        media_path=media_path,
        pending_polls=pending_polls,
    )
    jimeng = RecordingProvider(
        "jimeng_web",
        available=jimeng_available,
        authenticated=jimeng_authenticated,
        media_path=media_path,
        pending_polls=pending_polls,
    )
    service = PipelineService(
        database=database,
        platform_service=PlatformStrategyService(),
        script_service=ScriptService(router),
        storyboard_service=StoryboardService(),
        render_service=RenderService(tmp_path / "outputs", ffmpeg_path=fake_ffmpeg, runner=FakeShellRunner()),
        volcengine_provider=volcengine,
        jimeng_web_provider=jimeng,
    )
    return service, volcengine, jimeng


def test_pipeline_uses_volcengine_for_broll_and_jimeng_for_avatar(tmp_path: Path) -> None:
    service, volcengine, jimeng = make_pipeline(tmp_path)
    job = service.run_job(BriefInput(topic="AI 短视频", requirements="", generation_engine=GenerationEngine.VOLCENGINE_API))

    assert job.current_stage.value == "review_ready"
    providers = {item.provider for item in job.generated_shots}
    assert providers == {"volcengine_api", "jimeng_web"}
    assert any(call.startswith("submit:broll") for call in volcengine.calls)
    assert any(call.startswith("submit:avatar") for call in jimeng.calls)


def test_pipeline_routes_everything_to_jimeng_when_engine_is_jimeng_web(tmp_path: Path) -> None:
    service, volcengine, jimeng = make_pipeline(tmp_path)
    job = service.run_job(BriefInput(topic="AI 短视频", requirements="", generation_engine=GenerationEngine.JIMENG_WEB))

    assert job.current_stage.value == "review_ready"
    assert all(item.provider == "jimeng_web" for item in job.generated_shots)
    assert not volcengine.calls
    assert any(call.startswith("submit:avatar") for call in jimeng.calls)
    assert any(call.startswith("submit:broll") for call in jimeng.calls)


def test_pipeline_fails_when_avatar_requires_jimeng_and_jimeng_not_authenticated(tmp_path: Path) -> None:
    service, _volcengine, _jimeng = make_pipeline(tmp_path, jimeng_authenticated=False)
    job = service.run_job(BriefInput(topic="AI 短视频", requirements="", generation_engine=GenerationEngine.VOLCENGINE_API))

    assert job.current_stage.value == "failed"
    assert job.last_error
    assert "即梦 Web" in job.last_error


def test_export_job_writes_final_mp4_when_real_media_exists(tmp_path: Path) -> None:
    service, _volcengine, _jimeng = make_pipeline(tmp_path)
    job = service.run_job(BriefInput(topic="AI 短视频", requirements=""))
    exported = service.export_job(job.id, "publish")

    assert exported["mp4_path"]
    assert Path(exported["mp4_path"]).exists()
    assert Path(exported["export_dir"], "timeline.srt").exists()


def test_process_job_marks_failure_summary(tmp_path: Path) -> None:
    service = PipelineService(
        database=Database(tmp_path / "app.db"),
        platform_service=PlatformStrategyService(),
        script_service=ExplodingScriptService(),
        storyboard_service=StoryboardService(),
        render_service=RenderService(tmp_path / "outputs"),
        volcengine_provider=RecordingProvider("volcengine_api"),
        jimeng_web_provider=RecordingProvider("jimeng_web"),
    )
    created = service.create_job(BriefInput(topic="AI 短视频", requirements=""))
    failed = service.process_job(created.id)

    assert failed.current_stage.value == "failed"
    assert failed.last_error
