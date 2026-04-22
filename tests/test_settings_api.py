from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from short_video_studio.main import create_app


def write_config(tmp_path: Path) -> Path:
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


def test_settings_can_save_env_keys_and_engine(tmp_path: Path) -> None:
    app = create_app(write_config(tmp_path))
    with TestClient(app) as client:
        before = client.get("/api/settings")
        assert before.status_code == 200
        assert before.json()["live_models_enabled"] is False
        assert before.json()["default_generation_engine"] == "volcengine_api"

        response = client.post(
            "/api/settings",
            json={
                "volcengine_access_key": "ak-test-123456",
                "volcengine_secret_key": "sk-test-abcdef",
                "dashscope_api_key": "dash-test-abcdef",
                "deepseek_api_key": "deepseek-test-xyz",
                "enable_live_models": True,
                "default_generation_engine": "jimeng_web",
            },
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["live_models_enabled"] is True
    assert payload["default_generation_engine"] == "jimeng_web"
    assert any(item["env_key"] == "VOLCENGINE_ACCESS_KEY" and item["present"] for item in payload["secrets"])
    assert any(item["env_key"] == "VOLCENGINE_SECRET_KEY" and item["present"] for item in payload["secrets"])

    env_file = tmp_path / ".env.local"
    assert env_file.exists()
    env_text = env_file.read_text(encoding="utf-8")
    assert 'VOLCENGINE_ACCESS_KEY="ak-test-123456"' in env_text
    assert 'VOLCENGINE_SECRET_KEY="sk-test-abcdef"' in env_text
    assert 'DASHSCOPE_API_KEY="dash-test-abcdef"' in env_text
    assert 'DEEPSEEK_API_KEY="deepseek-test-xyz"' in env_text

    config_text = (tmp_path / "config" / "app.yaml").read_text(encoding="utf-8")
    assert "enable_live_models: true" in config_text
    assert "default_generation_engine: jimeng_web" in config_text
