from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from .models import GenerationEngine, LicenseEdition, LicenseMode

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = PACKAGE_DIR.parent.parent
DEFAULT_CONFIG_PATH = PROJECT_DIR / "config" / "app.yaml"


class AppSettings(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8788
    allowed_hosts: list[str] = Field(default_factory=lambda: ["127.0.0.1", "::1", "localhost"])
    database_path: str = "data/app.db"
    output_dir: str = "data/outputs"
    ffmpeg_path: str = ""
    enable_live_models: bool = False
    default_generation_engine: GenerationEngine = GenerationEngine.VOLCENGINE_API


class LicenseConfig(BaseModel):
    edition: LicenseEdition = LicenseEdition.PRO
    mode: LicenseMode = LicenseMode.LICENSED
    issued_to: str = "local-dev"
    license_key: str = ""
    trial_started_at: str | None = None
    expires_at: str | None = None
    allowed_machines: list[str] = Field(default_factory=list)
    feature_overrides: dict[str, bool] = Field(default_factory=dict)


class ProviderRouteRule(BaseModel):
    primary: list[GenerationEngine] = Field(default_factory=list)
    fallback: list[GenerationEngine] = Field(default_factory=list)


class ProviderRoutingConfig(BaseModel):
    avatar: ProviderRouteRule = Field(
        default_factory=lambda: ProviderRouteRule(
            primary=[GenerationEngine.JIMENG_WEB],
            fallback=[],
        )
    )
    broll: ProviderRouteRule = Field(
        default_factory=lambda: ProviderRouteRule(
            primary=[GenerationEngine.VOLCENGINE_API],
            fallback=[GenerationEngine.JIMENG_WEB],
        )
    )


class VolcengineApiConfig(BaseModel):
    enabled: bool = True
    scheme: str = "https"
    host: str = "visual.volcengineapi.com"
    path: str = "/"
    region: str = "cn-beijing"
    service: str = "cv"
    version: str = "2022-08-31"
    submit_action: str = "CVSync2AsyncSubmitTask"
    query_action: str = "CVSync2AsyncGetResult"
    cancel_action: str = ""
    access_key_env: str = "VOLCENGINE_ACCESS_KEY"
    secret_key_env: str = "VOLCENGINE_SECRET_KEY"
    default_ratio: str = "9:16"
    avatar_duration_seconds: int = 5
    broll_duration_seconds: int = 4
    avatar_req_key: str = "jimeng_avatar_video"
    broll_req_key: str = "jimeng_text_to_video"
    avatar_model_version: str = "seedance2.0"
    broll_model_version: str = "seedance2.0fast"
    queue_timeout_seconds: int = 900
    poll_interval_seconds: int = 5
    timeout_seconds: int = 120
    submit_payload_template: dict[str, Any] = Field(
        default_factory=lambda: {
            "req_key": "{req_key}",
            "prompt": "{prompt}",
            "parameters": {
                "prompt": "{prompt}",
                "ratio": "{ratio}",
                "duration": "{duration}",
                "model_version": "{model_version}",
                "mode": "{mode}",
            },
        }
    )
    query_payload_template: dict[str, Any] = Field(default_factory=lambda: {"task_id": "{job_id}"})
    cancel_payload_template: dict[str, Any] = Field(default_factory=lambda: {"task_id": "{job_id}"})


class JimengWebConfig(BaseModel):
    enabled: bool = True
    login_url: str = "https://jimeng.jianying.com/ai-tool"
    create_url: str = "https://jimeng.jianying.com/ai-tool/home?type=video&workspace=undefined"
    history_url: str = "https://jimeng.jianying.com/ai-tool/home?type=video&workspace=undefined"
    browser_channel: str = "chrome"
    edge_executable: str = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    edge_user_data_dir: str = r"C:\Users\Administrator\AppData\Local\Microsoft\Edge\User Data"
    edge_profile_name: str = "Default"
    managed_profile_dir: str = "data/jimeng-web/managed-profile"
    storage_state_path: str = "data/jimeng-web/storage-state.json"
    metadata_path: str = "data/jimeng-web/state-meta.json"
    edge_import_dir: str = "data/jimeng-web/edge-profile-import"
    downloads_dir: str = "data/outputs/jimeng-web-downloads"
    debug_dir: str = "data/outputs/jimeng-web-debug"
    bootstrap_timeout_seconds: int = 240
    timeout_seconds: int = 180
    poll_interval_seconds: int = 8
    queue_timeout_seconds: int = 900
    prompt_selectors: list[str] = Field(
        default_factory=lambda: [
            "div[contenteditable='true'][role='textbox']",
            "[contenteditable='true']",
            "input[placeholder*='提示']",
            "textarea",
            "textarea[placeholder*='Prompt']",
        ]
    )
    submit_selectors: list[str] = Field(
        default_factory=lambda: [
            "button[class*='submit-button']",
            "button[class*='collapsed-submit-button']",
            "[class*='collapsed-submit-button-container'] button",
            "button:has-text('生成')",
            "button:has-text('立即生成')",
        ]
    )
    logged_in_selectors: list[str] = Field(
        default_factory=lambda: [
            "button:has-text('创作')",
            "a:has-text('创作')",
            "[class*='avatar']",
            "[data-testid='account-entry']",
        ]
    )
    task_card_selectors: list[str] = Field(
        default_factory=lambda: [
            "[class*='task']",
            "[class*='history']",
            "[data-testid='task-card']",
        ]
    )
    download_selectors: list[str] = Field(
        default_factory=lambda: [
            "button:has-text('下载')",
            "a:has-text('下载')",
        ]
    )
    result_video_selectors: list[str] = Field(
        default_factory=lambda: [
            "video",
            "a[href$='.mp4']",
            "source[src$='.mp4']",
        ]
    )


class CodexExecConfig(BaseModel):
    enabled: bool = True
    executable: str = "codex"
    model: str = "gpt-5.4"
    workspace_root: str = "."
    timeout_seconds: int = 300
    skip_git_repo_check: bool = True
    ephemeral: bool = True


class ScriptModelEndpointConfig(BaseModel):
    alias: str
    provider: str
    model: str
    base_url: str
    api_key_env: str
    purpose: str


class ScriptModelRoutingConfig(BaseModel):
    hard_problem_model: str = "deepseek-reasoner"
    priority: list[str] = Field(default_factory=list)
    endpoints: list[ScriptModelEndpointConfig] = Field(default_factory=list)

    def get_endpoint(self, alias: str) -> ScriptModelEndpointConfig | None:
        for endpoint in self.endpoints:
            if endpoint.alias == alias:
                return endpoint
        return None


class ProviderGroupConfig(BaseModel):
    volcengine_api: VolcengineApiConfig = Field(default_factory=VolcengineApiConfig)
    jimeng_web: JimengWebConfig = Field(default_factory=JimengWebConfig)
    codex_exec: CodexExecConfig = Field(default_factory=CodexExecConfig)


class AppConfig(BaseModel):
    app: AppSettings = Field(default_factory=AppSettings)
    license: LicenseConfig = Field(default_factory=LicenseConfig)
    provider_routing: ProviderRoutingConfig = Field(default_factory=ProviderRoutingConfig)
    providers: ProviderGroupConfig = Field(default_factory=ProviderGroupConfig)
    script_model_routing: ScriptModelRoutingConfig = Field(default_factory=ScriptModelRoutingConfig)

    @property
    def database_path(self) -> Path:
        return resolve_path(self.app.database_path)

    @property
    def output_dir(self) -> Path:
        return resolve_path(self.app.output_dir)

    @property
    def ffmpeg_path(self) -> Path | None:
        if not self.app.ffmpeg_path:
            return None
        return resolve_path(self.app.ffmpeg_path)


def resolve_path(value: str) -> Path:
    candidate = Path(value)
    if candidate.is_absolute():
        return candidate
    return (PROJECT_DIR / candidate).resolve()


def load_config(config_path: str | Path | None = None) -> AppConfig:
    resolved = Path(config_path).resolve() if config_path else DEFAULT_CONFIG_PATH
    raw = yaml.safe_load(resolved.read_text(encoding="utf-8")) or {}
    return AppConfig.model_validate(raw)
