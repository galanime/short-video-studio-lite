from __future__ import annotations

import subprocess
import time
from typing import Mapping

from pydantic import BaseModel


class CompletedCommand(BaseModel):
    code: int
    stdout: str
    stderr: str
    duration_ms: int


class ShellRunner:
    def run(
        self,
        command: list[str],
        timeout_seconds: int = 60,
        env: Mapping[str, str] | None = None,
        stdin_text: str | None = None,
    ) -> CompletedCommand:
        start = time.perf_counter()
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                input=stdin_text,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds,
                env=dict(env) if env else None,
            )
        except subprocess.TimeoutExpired as exc:
            duration_ms = int((time.perf_counter() - start) * 1000)
            stdout = exc.stdout if isinstance(exc.stdout, str) else ""
            stderr = exc.stderr if isinstance(exc.stderr, str) else ""
            if not stderr:
                stderr = f"Command timed out after {timeout_seconds}s"
            return CompletedCommand(
                code=124,
                stdout=stdout.strip(),
                stderr=stderr.strip(),
                duration_ms=duration_ms,
            )
        duration_ms = int((time.perf_counter() - start) * 1000)
        return CompletedCommand(
            code=completed.returncode,
            stdout=(completed.stdout or "").strip(),
            stderr=(completed.stderr or "").strip(),
            duration_ms=duration_ms,
        )
