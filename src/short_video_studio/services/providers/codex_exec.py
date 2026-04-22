from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

from ...config import CodexExecConfig, resolve_path
from ...models import ProviderHealth
from .base import ProviderUnavailableError
from .shell_runner import ShellRunner


class CodexExecProvider:
    provider_name = "codex-exec"

    def __init__(self, config: CodexExecConfig, output_dir: Path, runner: ShellRunner | None = None) -> None:
        self.config = config
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.runner = runner or ShellRunner()

    def doctor(self) -> ProviderHealth:
        if not self.config.enabled:
            return ProviderHealth(
                provider=self.provider_name,
                ok=False,
                available=False,
                authenticated=False,
                messages=["Codex exec provider 已禁用。"],
                metadata={"enabled": False},
            )

        version_result = self.runner.run(["cmd.exe", "/c", self.config.executable, "--version"], timeout_seconds=20)
        if version_result.code != 0:
            return ProviderHealth(
                provider=self.provider_name,
                ok=False,
                available=False,
                authenticated=False,
                messages=["未找到 codex CLI。"],
                metadata={"version_check": version_result.model_dump(mode="json")},
            )

        login_result = self.runner.run(["cmd.exe", "/c", self.config.executable, "login", "status"], timeout_seconds=20)
        login_output = "\n".join(part for part in [login_result.stdout, login_result.stderr] if part).strip()
        authenticated = login_result.code == 0 and "Logged in" in login_output
        messages = [f"Codex CLI 已就绪，默认模型：{self.config.model}。"]
        if authenticated:
            messages.append(login_output)
        else:
            messages.append("Codex CLI 已安装，但尚未检测到 ChatGPT 登录态。")

        return ProviderHealth(
            provider=self.provider_name,
            ok=version_result.code == 0,
            available=version_result.code == 0,
            authenticated=authenticated,
            messages=messages,
            metadata={
                "version_stdout": version_result.stdout,
                "login_stdout": login_result.stdout,
                "login_stderr": login_result.stderr,
                "workspace_root": str(self.workspace_root),
                "model": self.config.model,
            },
        )

    @property
    def workspace_root(self) -> Path:
        return resolve_path(self.config.workspace_root)

    def generate_json(self, prompt: str, model: str | None = None) -> dict[str, object]:
        health = self.doctor()
        if not health.available or not health.authenticated:
            raise ProviderUnavailableError("Codex CLI 当前不可用，或尚未登录。")

        request_id = uuid4().hex
        target_file = self.output_dir / f"codex-script-{request_id}.json"
        command = ["cmd.exe", "/c", self.config.executable, "exec"]
        if self.config.skip_git_repo_check:
            command.append("--skip-git-repo-check")
        if self.config.ephemeral:
            command.append("--ephemeral")
        command.extend(
            [
                "-m",
                model or self.config.model,
                "-C",
                str(self.workspace_root),
                "-o",
                str(target_file),
                "-",
            ]
        )
        result = self.runner.run(
            command,
            timeout_seconds=self.config.timeout_seconds,
            stdin_text=prompt,
        )
        if result.code != 0:
            raise ProviderUnavailableError(result.stderr or result.stdout or "Codex exec 调用失败。")
        if not target_file.exists():
            raise ProviderUnavailableError("Codex exec 已完成，但未写出结果文件。")
        try:
            return json.loads(target_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ProviderUnavailableError(f"Codex exec 输出不是合法 JSON: {exc}") from exc
