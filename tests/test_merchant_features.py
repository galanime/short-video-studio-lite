from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from short_video_studio.main import create_app


def write_config(tmp_path: Path, *, edition: str, mode: str) -> Path:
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
  enable_live_models: false
  default_generation_engine: "volcengine_api"
license:
  edition: "{edition}"
  mode: "{mode}"
  issued_to: "pytest"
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


def merchant_brief() -> dict[str, object]:
    return {
        "topic": "How to sell a merchant workflow in short-form video",
        "product_name": "Merchant Video Studio",
        "industry": "saas",
        "requirements": "merchant-facing conversion video",
        "selling_points": ["private deployment", "review-ready export"],
        "offer": "Book a demo this week",
        "target_customer": "small business operators",
        "cta": "Save this and ask for the checklist.",
        "platforms": ["douyin", "xiaohongshu"],
        "generation_engine": "volcengine_api",
        "template_pack_id": "merchant-knowledge-sales",
    }


def wait_for_terminal_job(client: TestClient, job_id: str) -> dict[str, object]:
    deadline = time.time() + 8
    current: dict[str, object] = {}
    while time.time() < deadline:
        current = client.get(f"/api/jobs/{job_id}").json()["job"]
        if current["current_stage"] in {"review_ready", "done", "failed"}:
            return current
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} did not reach terminal stage in time")


def test_pro_community_mode_requires_approval_before_export(tmp_path: Path) -> None:
    app = create_app(write_config(tmp_path, edition="pro", mode="community"))
    with TestClient(app) as client:
        created = client.post("/api/jobs/run", json=merchant_brief()).json()
        current = wait_for_terminal_job(client, created["id"])
        assert current["current_stage"] == "review_ready"
        assert current["approval_state"] == "pending"

        response = client.post("/api/exports", json={"job_id": created["id"], "export_label": "publish"})
        assert response.status_code == 409
        assert "approval_required" in response.json()["detail"]

        approved = client.post(f"/api/jobs/{created['id']}/approve", json={"approval_notes": "ok"})
        assert approved.status_code == 200
        assert approved.json()["job"]["approval_state"] == "approved"

        exported = client.post("/api/exports", json={"job_id": created["id"], "export_label": "publish"})
        assert exported.status_code == 200
        assert exported.json()["mp4_path"] is None


def test_lite_mode_uses_mock_providers(tmp_path: Path) -> None:
    app = create_app(write_config(tmp_path, edition="lite", mode="community"))
    with TestClient(app) as client:
        created = client.post("/api/jobs/run", json=merchant_brief()).json()
        current = wait_for_terminal_job(client, created["id"])

    assert current["current_stage"] == "review_ready"
    assert all(item["dry_run"] for item in current["generated_shots"])
    assert all(str(item["provider"]).startswith("mock") for item in current["generated_shots"])


def test_batch_import_creates_trackable_jobs(tmp_path: Path) -> None:
    app = create_app(write_config(tmp_path, edition="pro", mode="licensed"))
    csv_text = "\n".join(
        [
            "product_name,topic,industry,selling_points,offer,target_customer,cta,template_pack_id,generation_engine",
            '"Merchant Video Studio","How to sell deployment","saas","private deployment|repeatable workflow","Book a demo","operators","Save and ask for the checklist.","merchant-knowledge-sales","volcengine_api"',
            '"Weekend Store Promo","How to announce a flash sale","local_store","foot traffic|limited offer","Weekend only","nearby buyers","Message the store today.","merchant-local-store","volcengine_api"',
        ]
    )
    with TestClient(app) as client:
        response = client.post(
            "/api/batches/import",
            json={
                "csv_text": csv_text,
                "name": "merchant-batch",
                "template_pack_id": "merchant-single-product",
                "generation_engine": "volcengine_api",
                "auto_enqueue": False,
            },
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["name"] == "merchant-batch"
        assert len(payload["items"]) == 2
        assert all(item["job_id"] for item in payload["items"])


def test_benchmark_endpoint_summarizes_recent_jobs(tmp_path: Path) -> None:
    app = create_app(write_config(tmp_path, edition="lite", mode="community"))
    with TestClient(app) as client:
        created = client.post("/api/jobs/run", json=merchant_brief()).json()
        wait_for_terminal_job(client, created["id"])
        response = client.post("/api/benchmarks/run", json={"recent_limit": 10})

    assert response.status_code == 200
    payload = response.json()
    assert payload["recent_job_count"] >= 1
    assert "merchant-knowledge-sales" in payload["template_pack_usage"]
