from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from short_video_studio.config import JimengWebConfig, VolcengineApiConfig
from short_video_studio.services.providers.jimeng_web import JimengWebAutomationProvider
from short_video_studio.services.providers.volcengine_api import VolcengineVideoProvider


def test_jimeng_web_doctor_reports_missing_state_then_authenticated(tmp_path: Path) -> None:
    config = JimengWebConfig(
        storage_state_path=str(tmp_path / "state.json"),
        metadata_path=str(tmp_path / "meta.json"),
        downloads_dir=str(tmp_path / "downloads"),
        debug_dir=str(tmp_path / "debug"),
        managed_profile_dir=str(tmp_path / "managed-profile"),
    )
    provider = JimengWebAutomationProvider(config=config, output_dir=tmp_path / "outputs")
    provider._playwright_status = lambda: (True, "Python Playwright 已可用。")  # type: ignore[method-assign]

    initial = provider.doctor()
    assert initial.available is True
    assert initial.authenticated is False
    assert initial.metadata["browser_state_present"] is False

    Path(provider.storage_state_path).write_text("{}", encoding="utf-8")
    Path(provider.metadata_path).write_text(
        json.dumps({"last_bootstrap_at": "2026-04-21T10:00:00+08:00", "last_selector_check": "ok"}),
        encoding="utf-8",
    )
    provider._check_authenticated_session = lambda force=False: (True, "即梦 Web 网页登录态有效，可直接用于自动化任务。")  # type: ignore[method-assign]
    second = provider.doctor()
    assert second.authenticated is True
    assert second.metadata["browser_state_present"] is True


def test_jimeng_web_logout_clears_storage_state(tmp_path: Path) -> None:
    config = JimengWebConfig(
        storage_state_path=str(tmp_path / "state.json"),
        metadata_path=str(tmp_path / "meta.json"),
        managed_profile_dir=str(tmp_path / "managed-profile"),
    )
    provider = JimengWebAutomationProvider(config=config, output_dir=tmp_path / "outputs")
    provider._playwright_status = lambda: (True, "Python Playwright 已可用。")  # type: ignore[method-assign]
    Path(provider.storage_state_path).write_text("{}", encoding="utf-8")
    Path(provider.metadata_path).write_text("{}", encoding="utf-8")

    health = provider.logout()

    assert health.authenticated is False
    assert not Path(provider.storage_state_path).exists()
    assert not Path(provider.metadata_path).exists()


def test_jimeng_web_records_workspace_from_generate_request(tmp_path: Path) -> None:
    config = JimengWebConfig(
        storage_state_path=str(tmp_path / "state.json"),
        metadata_path=str(tmp_path / "meta.json"),
        managed_profile_dir=str(tmp_path / "managed-profile"),
    )
    provider = JimengWebAutomationProvider(config=config, output_dir=tmp_path / "outputs")
    record: dict[str, str] = {}

    provider._record_browser_request(
        record,
        "https://jimeng.jianying.com/mweb/v1/aigc_draft/generate",
        json.dumps(
            {
                "submit_id": "submit-123",
                "extend": {"workspace_id": 11985387127820},
            }
        ),
    )

    assert record["submit_id"] == "submit-123"
    assert record["workspace_id"] == "11985387127820"
    assert record["workspace_url"].endswith("workspace=11985387127820")


def test_jimeng_web_submit_reuses_recent_active_task(tmp_path: Path) -> None:
    config = JimengWebConfig(
        storage_state_path=str(tmp_path / "state.json"),
        metadata_path=str(tmp_path / "meta.json"),
        downloads_dir=str(tmp_path / "downloads"),
        managed_profile_dir=str(tmp_path / "managed-profile"),
    )
    provider = JimengWebAutomationProvider(config=config, output_dir=tmp_path / "outputs")
    provider._ensure_authenticated = lambda: None  # type: ignore[method-assign]

    provider.tasks_dir.mkdir(parents=True, exist_ok=True)
    existing = {
        "job_id": "jimeng-web-existing",
        "prompt": "same prompt",
        "mode": "video",
        "status": "processing",
        "provider": "jimeng_web",
        "submitted_at": datetime.now(UTC).isoformat(),
    }
    (provider.tasks_dir / "jimeng-web-existing.json").write_text(
        json.dumps(existing, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    submission = provider.submit(prompt="same prompt", mode="video", assets=[])

    assert submission.job_id == "jimeng-web-existing"
    assert submission.raw["deduplicated"] is True
    assert len(list(provider.tasks_dir.glob("jimeng-web-*.json"))) == 1


class FakeResponse:
    def __init__(self, *, status_code: int = 200, json_data: object | None = None, text: str = "") -> None:
        self.status_code = status_code
        self._json_data = json_data if json_data is not None else {}
        self.text = text
        self.content = b"video-bytes"

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(self.text or f"http {self.status_code}")

    def json(self):
        return self._json_data


class FakeHttpClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, object | None]] = []

    def get(self, url: str, timeout: int | None = None):
        self.calls.append(("GET", url, timeout))
        return FakeResponse(status_code=200, text="ok")

    def post(self, url: str, content: bytes, headers: dict[str, str]):
        self.calls.append(("POST", url, headers))
        return FakeResponse(json_data={"task_id": "task-123"})


def test_volcengine_doctor_and_submit_use_configured_actions(tmp_path: Path, monkeypatch) -> None:
    client = FakeHttpClient()
    config = VolcengineApiConfig()
    provider = VolcengineVideoProvider(config=config, output_dir=tmp_path / "outputs", client=client)  # type: ignore[arg-type]
    monkeypatch.setenv("VOLCENGINE_ACCESS_KEY", "ak-test")
    monkeypatch.setenv("VOLCENGINE_SECRET_KEY", "sk-test")

    health = provider.doctor()
    assert health.available is True
    assert health.authenticated is True
    assert health.metadata["submit_action"] == config.submit_action

    submission = provider.submit(prompt="生成一个测试镜头", mode="broll", assets=[])
    assert submission.job_id == "task-123"
    assert any("Action=CVSync2AsyncSubmitTask" in str(call[1]) for call in client.calls if call[0] == "POST")
