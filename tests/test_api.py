from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from short_video_studio.main import create_app


def write_config(tmp_path: Path, enable_live_models: bool = False) -> Path:
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    config_path = config_dir / "app.yaml"
    config_path.write_text(
        f"""
app:
  host: "127.0.0.1"
  port: 8788
  allowed_hosts: ["127.0.0.1", "::1", "localhost"]
  database_path: "{(tmp_path / 'app.db').as_posix()}"
  output_dir: "{(tmp_path / 'outputs').as_posix()}"
  ffmpeg_path: ""
  enable_live_models: {str(enable_live_models).lower()}
  default_generation_engine: "volcengine_api"
providers:
  volcengine_api:
    enabled: false
  jimeng_web:
    enabled: false
  codex_exec:
    enabled: false
script_model_routing:
  hard_problem_model: "deepseek-reasoner"
  priority: ["gpt-5.4", "qwen-max-latest", "qwen-plus-latest", "deepseek-chat"]
  endpoints: []
        """,
        encoding="utf-8",
    )
    return config_path


def base_brief() -> dict[str, object]:
    return {
        "topic": "如何用 AI 做知识口播",
        "requirements": "适配抖音和小红书",
        "platforms": ["douyin", "xiaohongshu"],
        "generation_engine": "volcengine_api",
    }


def test_expand_brief_returns_two_platform_variants(tmp_path: Path) -> None:
    app = create_app(write_config(tmp_path))
    with TestClient(app) as client:
        response = client.post("/api/briefs/expand", json=base_brief())
    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 2
    assert {item["platform"] for item in payload} == {"douyin", "xiaohongshu"}


def test_run_job_returns_queued_then_fails_without_real_provider(tmp_path: Path) -> None:
    app = create_app(write_config(tmp_path))
    with TestClient(app) as client:
        response = client.post("/api/jobs/run", json=base_brief())
        assert response.status_code == 200
        created = response.json()
        assert created["current_stage"] == "queued"
        assert created["generated_shots"] == []

        deadline = time.time() + 5
        current = created
        while time.time() < deadline:
            current = client.get(f"/api/jobs/{created['id']}").json()["job"]
            if current["current_stage"] in {"review_ready", "done", "failed"}:
                break
            time.sleep(0.05)

    assert current["current_stage"] == "failed"
    assert current["last_error"]
    assert "火山引擎" in current["last_error"]


def test_export_requires_review_ready_job(tmp_path: Path) -> None:
    app = create_app(write_config(tmp_path))
    with TestClient(app) as client:
        created = client.post("/api/jobs/run", json=base_brief()).json()
        deadline = time.time() + 5
        while time.time() < deadline:
            detail = client.get(f"/api/jobs/{created['id']}").json()["job"]
            if detail["current_stage"] in {"review_ready", "done", "failed"}:
                break
            time.sleep(0.05)
        response = client.post("/api/exports", json={"job_id": created["id"], "export_label": "publish"})
    assert response.status_code == 409
    assert "job_not_ready" in response.json()["detail"]


def test_refresh_job_endpoint_returns_events(tmp_path: Path) -> None:
    app = create_app(write_config(tmp_path))
    with TestClient(app) as client:
        created = client.post("/api/jobs/run", json=base_brief()).json()
        response = client.post(f"/api/jobs/{created['id']}/refresh", json={})
    assert response.status_code == 200
    payload = response.json()
    assert payload["job"]["id"] == created["id"]
    assert payload["events"]
