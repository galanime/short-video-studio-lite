from __future__ import annotations

from pathlib import Path

from short_video_studio.config import CodexExecConfig, ScriptModelEndpointConfig, ScriptModelRoutingConfig
from short_video_studio.models import BriefInput, Platform, PlatformVariant
from short_video_studio.services.providers.codex_exec import CodexExecProvider
from short_video_studio.services.providers.model_router import ScriptModelRouter
from short_video_studio.services.providers.shell_runner import CompletedCommand


class FakeCodexRunner:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def run(
        self,
        command: list[str],
        timeout_seconds: int = 60,
        env: dict[str, str] | None = None,
        stdin_text: str | None = None,
    ) -> CompletedCommand:
        self.calls.append(
            {
                "command": command,
                "timeout_seconds": timeout_seconds,
                "stdin_text": stdin_text,
            }
        )
        if "--version" in command:
            return CompletedCommand(code=0, stdout="codex-cli 0.121.0", stderr="", duration_ms=5)
        if "login" in command and "status" in command:
            return CompletedCommand(code=0, stdout="", stderr="Logged in using ChatGPT", duration_ms=5)
        if "exec" in command:
            output_path = Path(command[command.index("-o") + 1])
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text('{"hook":"from-codex","angle":"main-angle"}', encoding="utf-8")
            return CompletedCommand(
                code=0,
                stdout="warning: noisy plugin sync output",
                stderr="warning: analytics disabled",
                duration_ms=15,
            )
        raise AssertionError(f"Unexpected command: {command}")


class StubCodexProvider:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str | None]] = []

    def generate_json(self, prompt: str, model: str | None = None) -> dict[str, object]:
        self.calls.append((prompt, model))
        return {
            "hook": "3 seconds to understand the topic",
            "angle": "Codex primary script pass",
            "outline": ["Hook", "Problem", "Method", "CTA"],
            "script_lines": ["Start with the key point", "Explain the method", "Tell the viewer what to do next"],
            "call_to_action": "Save this workflow and run it today.",
        }


def test_codex_exec_provider_reads_json_from_output_file(tmp_path: Path) -> None:
    runner = FakeCodexRunner()
    provider = CodexExecProvider(
        config=CodexExecConfig(workspace_root=str(tmp_path), model="gpt-5.4"),
        output_dir=tmp_path / "outputs",
        runner=runner,
    )

    health = provider.doctor()
    assert health.available is True
    assert health.authenticated is True

    payload = provider.generate_json("Return JSON only.", model="gpt-5.4")
    assert payload == {"hook": "from-codex", "angle": "main-angle"}

    exec_call = next(call for call in runner.calls if "exec" in call["command"])
    assert exec_call["stdin_text"] == "Return JSON only."
    assert "-m" in exec_call["command"]
    assert "gpt-5.4" in exec_call["command"]


def test_model_router_prefers_codex_for_gpt54_without_openai_key() -> None:
    provider = StubCodexProvider()
    config = ScriptModelRoutingConfig(
        priority=["gpt-5.4"],
        endpoints=[
            ScriptModelEndpointConfig(
                alias="gpt-5.4",
                provider="codex",
                model="gpt-5.4",
                base_url="",
                api_key_env="",
                purpose="primary",
            )
        ],
    )
    router = ScriptModelRouter(config=config, enable_live_models=True, codex_provider=provider)
    brief = BriefInput(topic="AI short video", requirements="Need a concise creator script", platforms=[Platform.DOUYIN])
    variants = [
        PlatformVariant(
            platform=Platform.DOUYIN,
            title="AI short video workflow",
            opening_hook="How to ship faster with AI",
            angle="Practical automation",
            caption_style="high-contrast",
            tags=["#ai"],
        )
    ]

    draft, logs = router.generate_script_package(brief, variants)

    assert provider.calls
    assert draft["hook"] == "3 seconds to understand the topic"
    assert any("accepted via codex exec" in item for item in logs)
