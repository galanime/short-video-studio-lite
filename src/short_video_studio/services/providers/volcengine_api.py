from __future__ import annotations

import hashlib
import hmac
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx

from ...config import VolcengineApiConfig
from ...models import ProviderHealth, VideoJobState, VideoSubmission
from .base import ProviderUnavailableError, VideoProvider


class VolcengineVideoProvider(VideoProvider):
    provider_name = "volcengine_api"

    def __init__(self, config: VolcengineApiConfig, output_dir: Path, client: httpx.Client | None = None) -> None:
        self.config = config
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.client = client or httpx.Client(timeout=config.timeout_seconds, follow_redirects=True)

    def doctor(self) -> ProviderHealth:
        access_key = os.getenv(self.config.access_key_env, "")
        secret_key = os.getenv(self.config.secret_key_env, "")
        has_credentials = self.config.enabled and bool(access_key) and bool(secret_key)
        host_ok, host_message = self._check_host()
        messages = [host_message]
        if has_credentials:
            messages.append("检测到火山引擎 AK/SK，本地签名调用链已启用。")
        else:
            messages.append("缺少火山引擎 AK/SK，请先在 Setup Center 保存密钥。")
        return ProviderHealth(
            provider=self.provider_name,
            ok=has_credentials and host_ok,
            available=self.config.enabled and host_ok,
            authenticated=has_credentials,
            messages=messages,
            metadata={
                "host": self.config.host,
                "region": self.config.region,
                "service": self.config.service,
                "submit_action": self.config.submit_action,
                "query_action": self.config.query_action,
                "version": self.config.version,
            },
        )

    def submit(self, prompt: str, mode: str, assets: list[str]) -> VideoSubmission:
        self._ensure_available()
        payload = self._render_payload(
            self.config.submit_payload_template,
            {
                "prompt": prompt,
                "mode": mode,
                "ratio": self.config.default_ratio,
                "duration": str(self._duration_for_mode(mode)),
                "model_version": self._model_for_mode(mode),
                "req_key": self._req_key_for_mode(mode),
                "assets": json.dumps(assets, ensure_ascii=False),
            },
        )
        response_payload = self._signed_json_request(self.config.submit_action, payload)
        task_id = self._extract_task_id(response_payload)
        if not task_id:
            raise ProviderUnavailableError(f"火山引擎未返回任务 ID: {json.dumps(response_payload, ensure_ascii=False)}")
        return VideoSubmission(job_id=task_id, provider=self.provider_name, accepted=True, raw=response_payload)

    def poll(self, job_id: str) -> VideoJobState:
        self._ensure_available()
        payload = self._render_payload(self.config.query_payload_template, {"job_id": job_id})
        response_payload = self._signed_json_request(self.config.query_action, payload)
        return VideoJobState(
            job_id=job_id,
            provider=self.provider_name,
            status=self._extract_status(response_payload),
            progress=self._extract_progress(response_payload),
            output_urls=self._extract_output_urls(response_payload),
            raw=response_payload,
        )

    def download(self, job_id: str) -> dict[str, Any]:
        state = self.poll(job_id)
        target_dir = self.output_dir / "volcengine-downloads" / job_id
        target_dir.mkdir(parents=True, exist_ok=True)
        paths: list[str] = []
        for index, url in enumerate(state.output_urls):
            if not isinstance(url, str) or not url.startswith("http"):
                continue
            response = self.client.get(url)
            response.raise_for_status()
            suffix = Path(url.split("?", 1)[0]).suffix or ".mp4"
            target = target_dir / f"asset-{index + 1}{suffix}"
            target.write_bytes(response.content)
            paths.append(str(target))
        return {
            "paths": paths,
            "output_dir": str(target_dir),
            "raw": state.raw,
        }

    def cancel(self, job_id: str) -> None:
        if not self.config.cancel_action:
            return
        self._ensure_available()
        payload = self._render_payload(self.config.cancel_payload_template, {"job_id": job_id})
        self._signed_json_request(self.config.cancel_action, payload)

    def normalize(self, result: dict[str, Any]) -> dict[str, Any]:
        return {
            "provider": self.provider_name,
            "paths": result.get("paths") or [],
            "raw": result.get("raw") or result,
        }

    def _ensure_available(self) -> None:
        health = self.doctor()
        if not health.available:
            raise ProviderUnavailableError("火山引擎视频 provider 当前不可用。")
        if not health.authenticated:
            raise ProviderUnavailableError("火山引擎 AK/SK 未配置。")

    def _check_host(self) -> tuple[bool, str]:
        try:
            response = self.client.get(f"{self.config.scheme}://{self.config.host}", timeout=10)
            if response.status_code < 500:
                return True, f"火山引擎 host 可访问: {self.config.host}"
            return False, f"火山引擎 host 返回异常状态: {response.status_code}"
        except Exception as exc:
            return False, f"火山引擎 host 连通性检查失败: {exc}"

    def _signed_json_request(self, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        access_key = os.getenv(self.config.access_key_env, "")
        secret_key = os.getenv(self.config.secret_key_env, "")
        if not access_key or not secret_key:
            raise ProviderUnavailableError("缺少火山引擎 AK/SK。")

        now = datetime.now(UTC)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        query = urlencode(sorted({"Action": action, "Version": self.config.version}.items()))
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        payload_hash = hashlib.sha256(body).hexdigest()
        canonical_headers = (
            f"content-type:application/json\n"
            f"host:{self.config.host}\n"
            f"x-content-sha256:{payload_hash}\n"
            f"x-date:{amz_date}\n"
        )
        signed_headers = "content-type;host;x-content-sha256;x-date"
        canonical_request = "\n".join(
            [
                "POST",
                self.config.path,
                query,
                canonical_headers,
                signed_headers,
                payload_hash,
            ]
        )
        credential_scope = f"{date_stamp}/{self.config.region}/{self.config.service}/request"
        string_to_sign = "\n".join(
            [
                "HMAC-SHA256",
                amz_date,
                credential_scope,
                hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
            ]
        )
        signature = self._signature(secret_key, date_stamp, self.config.region, self.config.service, string_to_sign)
        authorization = (
            "HMAC-SHA256 "
            f"Credential={access_key}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, "
            f"Signature={signature}"
        )
        response = self.client.post(
            f"{self.config.scheme}://{self.config.host}{self.config.path}?{query}",
            content=body,
            headers={
                "Content-Type": "application/json",
                "Host": self.config.host,
                "X-Date": amz_date,
                "X-Content-Sha256": payload_hash,
                "Authorization": authorization,
            },
        )
        response.raise_for_status()
        try:
            return response.json()
        except json.JSONDecodeError as exc:
            raise ProviderUnavailableError(f"火山引擎返回了非 JSON 响应: {response.text}") from exc

    def _duration_for_mode(self, mode: str) -> int:
        return self.config.avatar_duration_seconds if mode == "avatar" else self.config.broll_duration_seconds

    def _model_for_mode(self, mode: str) -> str:
        return self.config.avatar_model_version if mode == "avatar" else self.config.broll_model_version

    def _req_key_for_mode(self, mode: str) -> str:
        return self.config.avatar_req_key if mode == "avatar" else self.config.broll_req_key

    def _signature(self, secret_key: str, date_stamp: str, region: str, service: str, string_to_sign: str) -> str:
        def sign(key: bytes, msg: str) -> bytes:
            return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()

        k_date = sign(("VOLC" + secret_key).encode("utf-8"), date_stamp)
        k_region = sign(k_date, region)
        k_service = sign(k_region, service)
        k_signing = sign(k_service, "request")
        return hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    def _render_payload(self, template: Any, mapping: dict[str, str]) -> Any:
        if isinstance(template, str):
            return template.format(**mapping)
        if isinstance(template, list):
            return [self._render_payload(item, mapping) for item in template]
        if isinstance(template, dict):
            return {key: self._render_payload(value, mapping) for key, value in template.items()}
        return template

    def _extract_task_id(self, payload: dict[str, Any]) -> str | None:
        for key in ("task_id", "id", "submit_id", "job_id"):
            value = self._deep_search(payload, key)
            if isinstance(value, str) and value:
                return value
        return None

    def _extract_status(self, payload: dict[str, Any]) -> str:
        for key in ("status", "state", "gen_status", "task_status"):
            value = self._deep_search(payload, key)
            if isinstance(value, str) and value:
                return value.lower()
        if self._extract_output_urls(payload):
            return "done"
        return "processing"

    def _extract_progress(self, payload: dict[str, Any]) -> float | None:
        value = self._deep_search(payload, "progress")
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _extract_output_urls(self, payload: dict[str, Any]) -> list[str]:
        urls: list[str] = []
        for key in ("output_urls", "urls", "video_urls", "image_urls"):
            value = self._deep_search(payload, key)
            if isinstance(value, list):
                urls.extend([item for item in value if isinstance(item, str)])
        result_url = self._deep_search(payload, "url")
        if isinstance(result_url, str):
            urls.append(result_url)
        deduped: list[str] = []
        for item in urls:
            if item not in deduped:
                deduped.append(item)
        return deduped

    def _deep_search(self, value: Any, target_key: str) -> Any:
        if isinstance(value, dict):
            if target_key in value:
                return value[target_key]
            for item in value.values():
                found = self._deep_search(item, target_key)
                if found is not None:
                    return found
        elif isinstance(value, list):
            for item in value:
                found = self._deep_search(item, target_key)
                if found is not None:
                    return found
        return None
