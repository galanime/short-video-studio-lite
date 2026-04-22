from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx

from ...config import JimengWebConfig, resolve_path
from ...models import JimengWebBootstrapResult, ProviderHealth, VideoJobState, VideoSubmission
from .base import ProviderUnavailableError, VideoProvider
from .jimeng_web_site import JimengWebSiteAdapter


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def parse_utc(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


class JimengWebAutomationProvider(VideoProvider):
    provider_name = "jimeng_web"
    dedupe_window = timedelta(hours=6)

    def __init__(self, config: JimengWebConfig, output_dir: Path, client: httpx.Client | None = None) -> None:
        self.config = config
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.client = client or httpx.Client(timeout=config.timeout_seconds, follow_redirects=True)
        self.storage_state_path = resolve_path(config.storage_state_path)
        self.metadata_path = resolve_path(config.metadata_path)
        self.edge_import_dir = resolve_path(config.edge_import_dir)
        self.managed_profile_dir = resolve_path(config.managed_profile_dir)
        self.edge_executable = Path(config.edge_executable)
        self.downloads_dir = resolve_path(config.downloads_dir)
        self.debug_dir = resolve_path(config.debug_dir)
        self.tasks_dir = self.downloads_dir.parent / "jimeng-web-tasks"
        self.adapter = JimengWebSiteAdapter(config)
        self.browser_channel = config.browser_channel or None

    def doctor(self) -> ProviderHealth:
        playwright_ready, playwright_message = self._playwright_status()
        browser_state_present = self.storage_state_path.exists()
        meta = self._read_metadata()
        authenticated = False
        metadata: dict[str, Any] = {
            "browser_state_present": browser_state_present,
            "managed_profile_present": self._managed_profile_present(),
            "last_bootstrap_at": meta.get("last_bootstrap_at", ""),
            "last_selector_check": meta.get("last_selector_check", ""),
            "last_session_check_at": meta.get("last_session_check_at", ""),
            "last_session_error": meta.get("last_session_error", ""),
            "session_valid": bool(meta.get("session_valid", False)),
            "storage_state_path": str(self.storage_state_path),
            "managed_profile_dir": str(self.managed_profile_dir),
            "create_url": self.config.create_url,
            "history_url": self.config.history_url,
        }
        messages = [playwright_message]
        if (browser_state_present or self._managed_profile_present()) and self.config.enabled and playwright_ready:
            authenticated, session_message = self._check_authenticated_session()
            meta = self._read_metadata()
            metadata.update(
                {
                    "last_selector_check": meta.get("last_selector_check", ""),
                    "last_session_check_at": meta.get("last_session_check_at", ""),
                    "last_session_error": meta.get("last_session_error", ""),
                    "session_valid": bool(meta.get("session_valid", False)),
                }
            )
            messages.append(session_message)
        elif browser_state_present or self._managed_profile_present():
            messages.append("检测到即梦 Web 本地会话资料，但当前无法验证其是否真的已登录。")
        else:
            messages.append("尚未检测到即梦 Web 登录态，请先执行浏览器 bootstrap。")
        return ProviderHealth(
            provider=self.provider_name,
            ok=self.config.enabled and playwright_ready,
            available=self.config.enabled and playwright_ready,
            authenticated=authenticated,
            messages=messages,
            metadata=metadata,
        )

    def bootstrap(self, headless: bool = False, timeout_seconds: int | None = None) -> JimengWebBootstrapResult:
        self._ensure_playwright()
        timeout = timeout_seconds or self.config.bootstrap_timeout_seconds
        self.storage_state_path.parent.mkdir(parents=True, exist_ok=True)
        self.debug_dir.mkdir(parents=True, exist_ok=True)

        with self._playwright() as playwright:
            launch_kwargs: dict[str, Any] = {"headless": headless}
            if self.browser_channel:
                launch_kwargs["channel"] = self.browser_channel
            browser = playwright.chromium.launch(**launch_kwargs)
            context = browser.new_context(accept_downloads=True)
            page = context.new_page()
            page.goto(self.config.create_url, wait_until="domcontentloaded")
            self.adapter.prepare_creation_page(page)
            if not headless:
                self._write_metadata(
                    {
                        **self._read_metadata(),
                        "last_bootstrap_started_at": utc_now(),
                    }
                )

            deadline = datetime.now().timestamp() + timeout
            authenticated = False
            loop_count = 0
            while datetime.now().timestamp() < deadline:
                loop_count += 1
                self.adapter.prepare_creation_page(page)
                if self.adapter.is_logged_in(page):
                    authenticated = True
                    break
                if loop_count % 5 == 0 and self.config.create_url not in page.url:
                    page.goto(self.config.create_url, wait_until="domcontentloaded")
                page.wait_for_timeout(1500)

            if not authenticated:
                self._write_debug_artifacts(page, "bootstrap-timeout")
                browser.close()
                raise ProviderUnavailableError("即梦 Web bootstrap 超时，未检测到登录成功状态。")

            context.storage_state(path=str(self.storage_state_path))
            self._write_metadata(
                {
                    **self._read_metadata(),
                    "last_bootstrap_at": utc_now(),
                    "last_selector_check": utc_now(),
                    "browser_channel": self.browser_channel or "",
                }
            )
            browser.close()

        health = self.doctor()
        return JimengWebBootstrapResult(
            started=True,
            authenticated=health.authenticated,
            message="即梦 Web 登录态已保存，可用于自动化任务。",
            storage_state_path=str(self.storage_state_path),
            health=health,
        )

    def logout(self) -> ProviderHealth:
        if self.storage_state_path.exists():
            self.storage_state_path.unlink()
        if self.metadata_path.exists():
            self.metadata_path.unlink()
        return self.doctor()

    def bootstrap_from_edge_profile(
        self,
        timeout_seconds: int | None = None,
        source_user_data_dir: str | None = None,
        profile_name: str | None = None,
    ) -> JimengWebBootstrapResult:
        self._ensure_playwright()
        timeout = timeout_seconds or self.config.bootstrap_timeout_seconds
        source_root = Path(source_user_data_dir or self.config.edge_user_data_dir)
        selected_profile = profile_name or self.config.edge_profile_name
        if not source_root.exists():
            raise ProviderUnavailableError(f"未找到 Edge 用户资料目录: {source_root}")

        if self._edge_process_running():
            raise ProviderUnavailableError("检测到 Microsoft Edge 仍在运行。请先关闭 Edge，再导入网页登录态。")

        import_root = self.edge_import_dir
        if import_root.exists():
            shutil.rmtree(import_root, ignore_errors=True)
        import_root.mkdir(parents=True, exist_ok=True)

        self._copy_edge_profile(source_root, import_root, selected_profile)

        with self._playwright() as playwright:
            launch_kwargs: dict[str, Any] = {"headless": True, "accept_downloads": True}
            if self.browser_channel:
                launch_kwargs["channel"] = "msedge" if self.browser_channel == "chrome" else self.browser_channel
            context = playwright.chromium.launch_persistent_context(str(import_root), **launch_kwargs)
            try:
                page = context.pages[0] if context.pages else context.new_page()
                page.goto(self.config.create_url, wait_until="domcontentloaded")
                deadline = datetime.now().timestamp() + timeout
                authenticated = False
                while datetime.now().timestamp() < deadline:
                    self.adapter.prepare_creation_page(page)
                    if self.adapter.is_logged_in(page):
                        authenticated = True
                        break
                    page.wait_for_timeout(1000)

                if not authenticated:
                    self._write_debug_artifacts(page, "edge-profile-import-failed")
                    raise ProviderUnavailableError("未能从本机 Edge 资料中导入即梦已登录状态，请先在 Edge 里登录即梦并关闭 Edge。")

                self.storage_state_path.parent.mkdir(parents=True, exist_ok=True)
                context.storage_state(path=str(self.storage_state_path))
                self._write_metadata(
                    {
                        **self._read_metadata(),
                        "last_bootstrap_at": utc_now(),
                        "last_selector_check": utc_now(),
                        "last_session_check_at": utc_now(),
                        "session_valid": True,
                        "last_session_error": "",
                        "bootstrap_source": "edge_profile_import",
                        "edge_user_data_dir": str(source_root),
                        "edge_profile_name": selected_profile,
                    }
                )
            finally:
                context.close()

        health = self.doctor()
        return JimengWebBootstrapResult(
            started=True,
            authenticated=health.authenticated,
            message="已从本机 Edge 登录资料导入即梦 Web 会话，可用于自动化任务。",
            storage_state_path=str(self.storage_state_path),
            health=health,
        )

    def submit(self, prompt: str, mode: str, assets: list[str]) -> VideoSubmission:
        self._ensure_authenticated()
        existing = self._find_recent_active_task(prompt=prompt, mode=mode)
        if existing is not None:
            existing["deduplicated"] = True
            existing["deduplicated_at"] = utc_now()
            self._write_task_record(str(existing["job_id"]), existing)
            return VideoSubmission(
                job_id=str(existing["job_id"]),
                provider=self.provider_name,
                accepted=True,
                raw=existing,
            )

        task_id = f"jimeng-web-{uuid4().hex[:10]}"
        task_dir = self.tasks_dir / task_id
        task_dir.mkdir(parents=True, exist_ok=True)
        record = {
            "job_id": task_id,
            "prompt": prompt,
            "mode": mode,
            "assets": assets,
            "submitted_at": utc_now(),
            "status": "submitted",
            "provider": self.provider_name,
        }

        with self._browser_context(accept_downloads=True) as (_browser, _context, page):
            page.on("request", lambda req: self._record_browser_request(record, req.url, req.post_data))
            self.adapter.open_creation_page(page)
            self.adapter.submit_generation(page, prompt)
            page.wait_for_timeout(2500)
            self._write_debug_artifacts(page, f"{task_id}-submitted")
            record["status"] = "processing"
            record["page_url"] = page.url

        self._write_task_record(task_id, record)
        return VideoSubmission(job_id=task_id, provider=self.provider_name, accepted=True, raw=record)

    def poll(self, job_id: str) -> VideoJobState:
        self._ensure_authenticated()
        record = self._read_task_record(job_id)
        if not record:
            raise ProviderUnavailableError(f"未找到即梦 Web 任务记录: {job_id}")

        with self._browser_context(accept_downloads=False) as (_browser, _context, page):
            snapshot = self.adapter.find_task(
                page,
                str(record.get("prompt", ""))[:24],
                source_url=self._task_source_url(record),
            )
            record["status"] = snapshot.status
            record["download_url"] = snapshot.download_url
            record["last_polled_at"] = utc_now()
            record["last_page_url"] = page.url
            self._write_task_record(job_id, record)

        return VideoJobState(
            job_id=job_id,
            provider=self.provider_name,
            status=str(record.get("status", "processing")),
            output_urls=[record["download_url"]] if record.get("download_url") else [],
            raw=record,
        )

    def download(self, job_id: str) -> dict[str, Any]:
        self._ensure_authenticated()
        record = self._read_task_record(job_id)
        if not record:
            raise ProviderUnavailableError(f"未找到即梦 Web 任务记录: {job_id}")

        target_dir = self.downloads_dir / job_id
        paths: list[str] = []
        with self._browser_context(accept_downloads=True) as (_browser, _context, page):
            snapshot = self.adapter.find_task(
                page,
                str(record.get("prompt", ""))[:24],
                source_url=self._task_source_url(record),
            )
            if snapshot.download_url and snapshot.download_url.startswith("http"):
                paths.extend(self._download_by_url(snapshot.download_url, target_dir))
            if not paths:
                paths.extend(self.adapter.download_task_media(page, target_dir))
            self._write_debug_artifacts(page, f"{job_id}-download")

        record["status"] = "done" if paths else str(record.get("status", "processing"))
        record["paths"] = paths
        record["last_download_at"] = utc_now()
        self._write_task_record(job_id, record)
        return {"paths": paths, "output_dir": str(target_dir), "raw": record}

    def cancel(self, job_id: str) -> None:
        record = self._read_task_record(job_id)
        if not record:
            return
        record["status"] = "cancelled"
        record["updated_at"] = utc_now()
        self._write_task_record(job_id, record)

    def normalize(self, result: dict[str, Any]) -> dict[str, Any]:
        return {
            "provider": self.provider_name,
            "paths": result.get("paths") or [],
            "raw": result.get("raw") or result,
        }

    def _download_by_url(self, url: str, target_dir: Path) -> list[str]:
        target_dir.mkdir(parents=True, exist_ok=True)
        response = self.client.get(url)
        response.raise_for_status()
        suffix = Path(url.split("?", 1)[0]).suffix or ".mp4"
        target = target_dir / f"jimeng-web{suffix}"
        target.write_bytes(response.content)
        return [str(target)]

    def _browser_context(self, accept_downloads: bool):
        self._ensure_playwright()
        return _PlaywrightContextManager(self, accept_downloads=accept_downloads)

    def _playwright_status(self) -> tuple[bool, str]:
        try:
            from playwright.sync_api import sync_playwright  # noqa: F401
        except Exception as exc:
            return False, f"Python Playwright 不可用: {exc}"
        if self.browser_channel:
            return True, f"Python Playwright 已可用，浏览器通道: {self.browser_channel}。"
        return True, "Python Playwright 已可用。"

    def _ensure_playwright(self) -> None:
        ok, message = self._playwright_status()
        if not ok:
            raise ProviderUnavailableError(message)

    def _ensure_authenticated(self) -> None:
        health = self.doctor()
        if not health.available:
            raise ProviderUnavailableError("即梦 Web 自动化当前不可用。")
        if not health.authenticated:
            raise ProviderUnavailableError("即梦 Web 尚未完成 bootstrap，请先在 Setup Center 保存网页登录态。")

    def _playwright(self):
        from playwright.sync_api import sync_playwright

        return sync_playwright()

    def _edge_process_running(self) -> bool:
        try:
            import subprocess

            result = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "if (Get-Process msedge -ErrorAction SilentlyContinue) { 'yes' } else { 'no' }"],
                capture_output=True,
                text=True,
                check=False,
            )
            return "yes" in (result.stdout or "").lower()
        except Exception:
            return False

    def _copy_edge_profile(self, source_root: Path, target_root: Path, profile_name: str) -> None:
        local_state = source_root / "Local State"
        if local_state.exists():
            shutil.copy2(local_state, target_root / "Local State")

        source_profile = source_root / profile_name
        if not source_profile.exists():
            raise ProviderUnavailableError(f"未找到 Edge 配置文件夹: {source_profile}")

        target_profile = target_root / profile_name
        target_profile.mkdir(parents=True, exist_ok=True)

        items_to_copy = [
            "Network",
            "Local Storage",
            "Session Storage",
            "IndexedDB",
            "WebStorage",
            "Preferences",
            "Secure Preferences",
            "Cookies",
        ]
        for item_name in items_to_copy:
            source_item = source_profile / item_name
            target_item = target_profile / item_name
            if not source_item.exists():
                continue
            if source_item.is_dir():
                shutil.copytree(source_item, target_item, dirs_exist_ok=True)
            else:
                target_item.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_item, target_item)

    def _check_authenticated_session(self, force: bool = False) -> tuple[bool, str]:
        if not self.storage_state_path.exists() and not self._managed_profile_present():
            return False, "尚未检测到即梦 Web 登录态，请先执行浏览器 bootstrap。"

        meta = self._read_metadata()
        last_session_check_at = parse_utc(meta.get("last_session_check_at"))
        session_valid = meta.get("session_valid")
        if (
            not force
            and isinstance(session_valid, bool)
            and last_session_check_at is not None
            and datetime.now(UTC) - last_session_check_at < timedelta(seconds=45)
        ):
            if session_valid:
                return True, "即梦 Web 网页登录态有效，可直接用于自动化任务。"
            return False, "检测到本地会话文件，但最近一次校验显示网页仍要求登录。"

        try:
            with self._browser_context(accept_downloads=False) as (_browser, _context, page):
                self.adapter.open_creation_page(page)
                session_valid = self.adapter.is_logged_in(page)
                if not session_valid:
                    self._write_debug_artifacts(page, "session-invalid")
        except Exception as exc:
            self._write_metadata(
                {
                    **meta,
                    "last_session_check_at": utc_now(),
                    "last_selector_check": utc_now(),
                    "session_valid": False,
                    "last_session_error": str(exc),
                }
            )
            return False, f"即梦 Web 会话校验失败: {exc}"

        self._write_metadata(
            {
                **meta,
                "last_session_check_at": utc_now(),
                "last_selector_check": utc_now(),
                "session_valid": bool(session_valid),
                "last_session_error": "",
            }
        )
        if session_valid:
            return True, "即梦 Web 网页登录态有效，可直接用于自动化任务。"
        return False, "检测到本地会话文件，但网页仍要求登录，请重新执行浏览器 bootstrap。"

    def _managed_profile_present(self) -> bool:
        return (self.managed_profile_dir / "Default").exists() and (self.managed_profile_dir / "Local State").exists()

    def _read_metadata(self) -> dict[str, Any]:
        if not self.metadata_path.exists():
            return {}
        return json.loads(self.metadata_path.read_text(encoding="utf-8"))

    def _write_metadata(self, payload: dict[str, Any]) -> None:
        self.metadata_path.parent.mkdir(parents=True, exist_ok=True)
        self.metadata_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _task_record_path(self, job_id: str) -> Path:
        return self.tasks_dir / f"{job_id}.json"

    def _read_task_record(self, job_id: str) -> dict[str, Any] | None:
        path = self._task_record_path(job_id)
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def _write_task_record(self, job_id: str, payload: dict[str, Any]) -> None:
        self.tasks_dir.mkdir(parents=True, exist_ok=True)
        self._task_record_path(job_id).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _write_debug_artifacts(self, page, stem: str) -> None:
        self.debug_dir.mkdir(parents=True, exist_ok=True)
        screenshot_path = self.debug_dir / f"{stem}.png"
        html_path = self.debug_dir / f"{stem}.html"
        try:
            page.screenshot(path=str(screenshot_path), full_page=True)
        except Exception:
            pass
        try:
            html_path.write_text(page.content(), encoding="utf-8")
        except Exception:
            pass

    def _record_browser_request(self, record: dict[str, Any], url: str, post_data: str | None) -> None:
        if "mweb/v1/aigc_draft/generate" in url:
            record["submit_request_url"] = url
            if not post_data:
                return
            try:
                payload = json.loads(post_data)
            except Exception:
                return
            submit_id = payload.get("submit_id")
            if submit_id:
                record["submit_id"] = str(submit_id)
            workspace_id = payload.get("extend", {}).get("workspace_id")
            if workspace_id not in (None, "", 0):
                record["workspace_id"] = str(workspace_id)
                record["workspace_url"] = self._workspace_url(workspace_id)
            return
        if "mweb/v1/get_history_queue_info" in url:
            record["history_queue_url"] = url

    def _workspace_url(self, workspace_id: Any) -> str:
        return f"https://jimeng.jianying.com/ai-tool/home?type=video&workspace={workspace_id}"

    def _task_source_url(self, record: dict[str, Any]) -> str:
        return str(record.get("workspace_url") or record.get("page_url") or self.config.history_url)

    def _find_recent_active_task(self, prompt: str, mode: str) -> dict[str, Any] | None:
        if not self.tasks_dir.exists():
            return None

        prompt_key = prompt.strip()
        cutoff = datetime.now(UTC) - self.dedupe_window
        for path in sorted(self.tasks_dir.glob("jimeng-web-*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue

            if str(record.get("provider", "")) != self.provider_name:
                continue
            if str(record.get("mode", "")) != mode:
                continue
            if str(record.get("prompt", "")).strip() != prompt_key:
                continue
            if str(record.get("status", "")) not in {"submitted", "processing"}:
                continue

            recorded_at = parse_utc(record.get("submitted_at")) or parse_utc(record.get("last_polled_at"))
            if recorded_at is None or recorded_at < cutoff:
                continue
            return record
        return None


class _PlaywrightContextManager:
    def __init__(self, provider: JimengWebAutomationProvider, accept_downloads: bool) -> None:
        self.provider = provider
        self.accept_downloads = accept_downloads
        self._playwright_cm = None
        self._playwright = None
        self.browser = None
        self.context = None
        self.page = None

    def __enter__(self):
        self._playwright_cm = self.provider._playwright()
        self._playwright = self._playwright_cm.__enter__()
        if self.provider._managed_profile_present():
            launch_kwargs: dict[str, Any] = {
                "headless": True,
                "accept_downloads": self.accept_downloads,
            }
            if self.provider.edge_executable.exists():
                launch_kwargs["executable_path"] = str(self.provider.edge_executable)
            elif self.provider.config.browser_channel:
                launch_kwargs["channel"] = self.provider.config.browser_channel
            self.context = self._playwright.chromium.launch_persistent_context(
                str(self.provider.managed_profile_dir),
                **launch_kwargs,
            )
            self.browser = None
            self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        else:
            launch_kwargs = {"headless": True}
            if self.provider.config.browser_channel:
                launch_kwargs["channel"] = self.provider.config.browser_channel
            self.browser = self._playwright.chromium.launch(**launch_kwargs)
            self.context = self.browser.new_context(
                storage_state=str(self.provider.storage_state_path),
                accept_downloads=self.accept_downloads,
            )
            self.page = self.context.new_page()
        return self.browser, self.context, self.page

    def __exit__(self, exc_type, exc, tb):
        if self.context is not None:
            self.context.close()
        if self.browser is not None:
            self.browser.close()
        if self._playwright_cm is not None:
            self._playwright_cm.__exit__(exc_type, exc, tb)
