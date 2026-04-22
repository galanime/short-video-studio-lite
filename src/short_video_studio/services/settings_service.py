from __future__ import annotations

import os
from pathlib import Path

import yaml

from ..models import (
    GenerationEngine,
    LicenseEdition,
    LicenseStatus,
    ProviderHealth,
    SecretStatus,
    SettingsSnapshot,
    SettingsUpdateRequest,
)


class SettingsService:
    SECRET_FIELDS = (
        ("VOLCENGINE_ACCESS_KEY", "Volcengine Access Key"),
        ("VOLCENGINE_SECRET_KEY", "Volcengine Secret Key"),
        ("DASHSCOPE_API_KEY", "Qwen / DashScope API Key"),
        ("DEEPSEEK_API_KEY", "DeepSeek API Key"),
    )

    def __init__(self, config_path: Path, env_file_path: Path) -> None:
        self.config_path = config_path
        self.env_file_path = env_file_path

    def load_env_file(self) -> dict[str, str]:
        values = self.read_env_file()
        for key, value in values.items():
            os.environ[key] = value
        return values

    def read_env_file(self) -> dict[str, str]:
        if not self.env_file_path.exists():
            return {}
        values: dict[str, str] = {}
        for raw_line in self.env_file_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key.strip()] = self._unquote(value.strip())
        return values

    def snapshot(
        self,
        *,
        live_models_enabled: bool,
        default_generation_engine: GenerationEngine,
        edition: LicenseEdition,
        license_status: LicenseStatus | None,
        codex_health: ProviderHealth,
        volcengine_health: ProviderHealth,
        jimeng_web_health: ProviderHealth,
    ) -> SettingsSnapshot:
        env_values = self.read_env_file()
        secrets: list[SecretStatus] = []
        for env_key, label in self.SECRET_FIELDS:
            value = os.getenv(env_key) or env_values.get(env_key, "")
            secrets.append(
                SecretStatus(
                    env_key=env_key,
                    label=label,
                    present=bool(value),
                    masked_value=self._mask_secret(value),
                )
            )
        return SettingsSnapshot(
            config_path=str(self.config_path),
            env_file_path=str(self.env_file_path),
            live_models_enabled=live_models_enabled,
            default_generation_engine=default_generation_engine,
            edition=edition,
            license=license_status,
            secrets=secrets,
            codex=codex_health,
            volcengine=volcengine_health,
            jimeng_web=jimeng_web_health,
        )

    def save(self, payload: SettingsUpdateRequest) -> None:
        env_values = self.read_env_file()
        updates = {
            "VOLCENGINE_ACCESS_KEY": payload.volcengine_access_key,
            "VOLCENGINE_SECRET_KEY": payload.volcengine_secret_key,
            "DASHSCOPE_API_KEY": payload.dashscope_api_key,
            "DEEPSEEK_API_KEY": payload.deepseek_api_key,
        }
        for key, value in updates.items():
            if value is None:
                continue
            if value == "":
                env_values.pop(key, None)
                os.environ.pop(key, None)
                continue
            env_values[key] = value
            os.environ[key] = value
        self._write_env_file(env_values)
        if payload.enable_live_models is not None or payload.default_generation_engine is not None:
            self._write_app_settings(
                enable_live_models=payload.enable_live_models,
                default_generation_engine=payload.default_generation_engine.value if payload.default_generation_engine else None,
            )

    def _write_env_file(self, values: dict[str, str]) -> None:
        lines = [
            "# Local secrets for Short Video Studio",
            "# This file is written by the in-app setup center.",
        ]
        for env_key, _label in self.SECRET_FIELDS:
            value = values.get(env_key)
            if value:
                lines.append(f'{env_key}="{self._escape_env_value(value)}"')
        self.env_file_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def _write_app_settings(self, *, enable_live_models: bool | None, default_generation_engine: str | None) -> None:
        raw = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) or {}
        raw.setdefault("app", {})
        if enable_live_models is not None:
            raw["app"]["enable_live_models"] = bool(enable_live_models)
        if default_generation_engine is not None:
            raw["app"]["default_generation_engine"] = default_generation_engine
        self.config_path.write_text(yaml.safe_dump(raw, allow_unicode=True, sort_keys=False), encoding="utf-8")

    def _mask_secret(self, value: str) -> str:
        if not value:
            return ""
        if len(value) <= 8:
            return "*" * len(value)
        return f"{value[:3]}{'*' * max(len(value) - 7, 4)}{value[-4:]}"

    def _escape_env_value(self, value: str) -> str:
        return value.replace("\\", "\\\\").replace('"', '\\"')

    def _unquote(self, value: str) -> str:
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        return value.replace('\\"', '"').replace("\\\\", "\\")
