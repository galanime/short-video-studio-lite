from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import DEFAULT_CONFIG_PATH
from .models import (
    ApproveJobRequest,
    BatchImportRequest,
    BatchRetryRequest,
    BenchmarkRequest,
    BriefInput,
    ExportRequest,
    GenerateScriptRequest,
    GenerateStoryboardRequest,
    JimengWebBootstrapRequest,
    JimengWebProfileImportRequest,
    SettingsUpdateRequest,
)
from .runtime import AppRuntime, build_runtime
from .services.pipeline_service import build_avatar_profile
from .services.providers.base import ProviderUnavailableError

PACKAGE_DIR = Path(__file__).resolve().parent
STATIC_DIR = PACKAGE_DIR / "static"
ASSETS_DIR = STATIC_DIR / "assets"


def get_runtime(request: Request) -> AppRuntime:
    return request.app.state.runtime


def reload_runtime(app: FastAPI) -> AppRuntime:
    runtime = build_runtime(getattr(app.state, "config_path", DEFAULT_CONFIG_PATH), recover_incomplete_jobs=False)
    app.state.runtime = runtime
    return runtime


def settings_snapshot(runtime: AppRuntime):
    return runtime.settings_service.snapshot(
        live_models_enabled=runtime.config.app.enable_live_models,
        default_generation_engine=runtime.config.app.default_generation_engine,
        edition=runtime.config.license.edition,
        license_status=runtime.license_service.status(),
        codex_health=runtime.codex_provider.doctor(),
        volcengine_health=runtime.volcengine_provider.doctor(),
        jimeng_web_health=runtime.jimeng_web_provider.doctor(),
    )


def ensure_local_access(request: Request, runtime: AppRuntime = Depends(get_runtime)) -> None:
    client_host = request.client.host if request.client else None
    if client_host in runtime.config.app.allowed_hosts or client_host == "testclient":
        return
    raise HTTPException(status_code=403, detail="local_access_only")


@asynccontextmanager
async def lifespan(app: FastAPI):
    runtime = build_runtime(getattr(app.state, "config_path", DEFAULT_CONFIG_PATH), recover_incomplete_jobs=True)
    app.state.runtime = runtime
    yield


def create_app(config_path: str | Path | None = None) -> FastAPI:
    app = FastAPI(title="Short Video Studio", version="0.4.0", lifespan=lifespan)
    app.state.config_path = Path(config_path).resolve() if config_path else DEFAULT_CONFIG_PATH
    if ASSETS_DIR.exists():
        app.mount("/assets", StaticFiles(directory=ASSETS_DIR), name="assets")

    @app.middleware("http")
    async def local_only_middleware(request: Request, call_next):
        runtime: AppRuntime | None = getattr(request.app.state, "runtime", None)
        if runtime:
            client_host = request.client.host if request.client else None
            if client_host not in runtime.config.app.allowed_hosts and client_host != "testclient":
                return JSONResponse(status_code=403, content={"detail": "local_access_only"})
        return await call_next(request)

    @app.get("/")
    def index(_: None = Depends(ensure_local_access)):
        index_file = STATIC_DIR / "index.html"
        if index_file.exists():
            return FileResponse(index_file)
        return HTMLResponse(
            "<html><body style='font-family: Segoe UI; padding: 32px;'>"
            "<h1>Short Video Studio</h1>"
            "<p>Frontend has not been built yet. Run npm.cmd run build from the web directory.</p>"
            "</body></html>"
        )

    @app.get("/api/status/overview")
    def status_overview(_: None = Depends(ensure_local_access), runtime: AppRuntime = Depends(get_runtime)):
        return runtime.overview()

    @app.get("/api/settings")
    def get_settings(_: None = Depends(ensure_local_access), runtime: AppRuntime = Depends(get_runtime)):
        return settings_snapshot(runtime)

    @app.post("/api/settings")
    def save_settings(
        payload: SettingsUpdateRequest,
        request: Request,
        _: None = Depends(ensure_local_access),
        runtime: AppRuntime = Depends(get_runtime),
    ):
        runtime.settings_service.save(payload)
        refreshed = reload_runtime(request.app)
        return settings_snapshot(refreshed)

    @app.get("/api/license/status")
    def get_license_status(_: None = Depends(ensure_local_access), runtime: AppRuntime = Depends(get_runtime)):
        return runtime.license_service.status()

    @app.get("/api/templates")
    def list_templates(_: None = Depends(ensure_local_access), runtime: AppRuntime = Depends(get_runtime)):
        return runtime.platform_service.list_template_packs()

    @app.get("/api/jobs")
    def list_jobs(_: None = Depends(ensure_local_access), runtime: AppRuntime = Depends(get_runtime)):
        return runtime.database.list_jobs(limit=12)

    @app.post("/api/briefs/expand")
    def expand_brief(brief: BriefInput, _: None = Depends(ensure_local_access), runtime: AppRuntime = Depends(get_runtime)):
        return runtime.platform_service.expand_brief(brief)

    @app.post("/api/scripts/generate")
    def generate_script(
        payload: GenerateScriptRequest,
        _: None = Depends(ensure_local_access),
        runtime: AppRuntime = Depends(get_runtime),
    ):
        variants = payload.variants or runtime.platform_service.expand_brief(payload.brief)
        return runtime.script_service.generate(payload.brief, variants)

    @app.post("/api/storyboards/generate")
    def generate_storyboard(
        payload: GenerateStoryboardRequest,
        _: None = Depends(ensure_local_access),
        runtime: AppRuntime = Depends(get_runtime),
    ):
        avatar = build_avatar_profile(payload.brief)
        return runtime.storyboard_service.generate(payload.script_draft, avatar)

    @app.post("/api/jobs/run")
    def run_job(brief: BriefInput, _: None = Depends(ensure_local_access), runtime: AppRuntime = Depends(get_runtime)):
        job = runtime.pipeline_service.create_job(brief)
        runtime.job_runner.enqueue(job.id)
        return job

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str, _: None = Depends(ensure_local_access), runtime: AppRuntime = Depends(get_runtime)):
        job = runtime.database.get_job(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="job_not_found")
        return {
            "job": job,
            "events": runtime.database.list_events(job_id),
        }

    @app.post("/api/jobs/{job_id}/refresh")
    def refresh_job(job_id: str, _: None = Depends(ensure_local_access), runtime: AppRuntime = Depends(get_runtime)):
        try:
            job = runtime.pipeline_service.refresh_job(job_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="job_not_found") from exc
        return {
            "job": job,
            "events": runtime.database.list_events(job_id),
        }

    @app.post("/api/jobs/{job_id}/approve")
    def approve_job(
        job_id: str,
        payload: ApproveJobRequest,
        _: None = Depends(ensure_local_access),
        runtime: AppRuntime = Depends(get_runtime),
    ):
        try:
            job = runtime.pipeline_service.approve_job(job_id, payload.approval_notes)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="job_not_found") from exc
        return {
            "job": job,
            "events": runtime.database.list_events(job_id),
        }

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel_job(job_id: str, _: None = Depends(ensure_local_access), runtime: AppRuntime = Depends(get_runtime)):
        try:
            return runtime.pipeline_service.cancel_job(job_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="job_not_found") from exc

    @app.post("/api/exports")
    def export_job(payload: ExportRequest, _: None = Depends(ensure_local_access), runtime: AppRuntime = Depends(get_runtime)):
        try:
            return runtime.pipeline_service.export_job(payload.job_id, payload.export_label)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="job_not_found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/api/publish-packs/{project_id}")
    def publish_pack(project_id: str, _: None = Depends(ensure_local_access), runtime: AppRuntime = Depends(get_runtime)):
        job = runtime.database.get_job(project_id)
        if not job or not job.publish_pack:
            raise HTTPException(status_code=404, detail="publish_pack_not_found")
        return job.publish_pack

    @app.get("/api/batches")
    def list_batches(_: None = Depends(ensure_local_access), runtime: AppRuntime = Depends(get_runtime)):
        return runtime.pipeline_service.list_batches()

    @app.get("/api/batches/{batch_id}")
    def get_batch(batch_id: str, _: None = Depends(ensure_local_access), runtime: AppRuntime = Depends(get_runtime)):
        try:
            return runtime.pipeline_service.get_batch(batch_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="batch_not_found") from exc

    @app.post("/api/batches/import")
    def import_batch(
        payload: BatchImportRequest,
        _: None = Depends(ensure_local_access),
        runtime: AppRuntime = Depends(get_runtime),
    ):
        try:
            batch = runtime.pipeline_service.import_batch(payload)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if payload.auto_enqueue:
            for item in batch.items:
                if item.job_id:
                    runtime.job_runner.enqueue(item.job_id)
        return batch

    @app.post("/api/batches/{batch_id}/retry")
    def retry_batch(
        batch_id: str,
        payload: BatchRetryRequest,
        _: None = Depends(ensure_local_access),
        runtime: AppRuntime = Depends(get_runtime),
    ):
        try:
            batch = runtime.pipeline_service.retry_batch(batch_id, only_failed=payload.only_failed)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="batch_not_found") from exc
        for item in batch.items:
            if item.job_id:
                runtime.job_runner.enqueue(item.job_id)
        return batch

    @app.post("/api/benchmarks/run")
    def run_benchmarks(
        payload: BenchmarkRequest,
        _: None = Depends(ensure_local_access),
        runtime: AppRuntime = Depends(get_runtime),
    ):
        return runtime.benchmark_service.run(recent_limit=payload.recent_limit)

    @app.post("/api/providers/volcengine/doctor")
    def volcengine_doctor(_: None = Depends(ensure_local_access), runtime: AppRuntime = Depends(get_runtime)):
        return runtime.volcengine_provider.doctor()

    @app.post("/api/providers/jimeng-web/doctor")
    def jimeng_web_doctor(_: None = Depends(ensure_local_access), runtime: AppRuntime = Depends(get_runtime)):
        return runtime.jimeng_web_provider.doctor()

    @app.post("/api/providers/jimeng-web/bootstrap")
    def jimeng_web_bootstrap(
        payload: JimengWebBootstrapRequest,
        request: Request,
        _: None = Depends(ensure_local_access),
        runtime: AppRuntime = Depends(get_runtime),
    ):
        if not hasattr(runtime.jimeng_web_provider, "bootstrap"):
            raise HTTPException(status_code=409, detail="mock_provider_has_no_bootstrap")
        try:
            result = runtime.jimeng_web_provider.bootstrap(
                headless=payload.headless,
                timeout_seconds=payload.timeout_seconds,
            )
        except ProviderUnavailableError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        refreshed = reload_runtime(request.app)
        return result.model_copy(update={"health": refreshed.jimeng_web_provider.doctor()})

    @app.post("/api/providers/jimeng-web/logout")
    def jimeng_web_logout(
        request: Request,
        _: None = Depends(ensure_local_access),
        runtime: AppRuntime = Depends(get_runtime),
    ):
        if not hasattr(runtime.jimeng_web_provider, "logout"):
            raise HTTPException(status_code=409, detail="mock_provider_has_no_logout")
        runtime.jimeng_web_provider.logout()
        refreshed = reload_runtime(request.app)
        return refreshed.jimeng_web_provider.doctor()

    @app.post("/api/providers/jimeng-web/import-edge-profile")
    def jimeng_web_import_edge_profile(
        payload: JimengWebProfileImportRequest,
        request: Request,
        _: None = Depends(ensure_local_access),
        runtime: AppRuntime = Depends(get_runtime),
    ):
        if not hasattr(runtime.jimeng_web_provider, "bootstrap_from_edge_profile"):
            raise HTTPException(status_code=409, detail="mock_provider_has_no_edge_import")
        try:
            result = runtime.jimeng_web_provider.bootstrap_from_edge_profile(
                timeout_seconds=payload.timeout_seconds,
                source_user_data_dir=payload.source_user_data_dir,
                profile_name=payload.profile_name,
            )
        except ProviderUnavailableError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        refreshed = reload_runtime(request.app)
        return result.model_copy(update={"health": refreshed.jimeng_web_provider.doctor()})

    @app.post("/api/providers/codex/doctor")
    def codex_doctor(_: None = Depends(ensure_local_access), runtime: AppRuntime = Depends(get_runtime)):
        return runtime.codex_provider.doctor()

    return app


app = create_app()
