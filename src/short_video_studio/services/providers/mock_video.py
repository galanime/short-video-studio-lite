from __future__ import annotations

import json
from pathlib import Path

from ...models import ProviderHealth, VideoJobState, VideoSubmission
from .base import VideoProvider


class MockVideoProvider(VideoProvider):
    def __init__(self, output_dir: Path, provider_name: str, engine_label: str) -> None:
        self.output_dir = output_dir
        self.provider_name = provider_name
        self.engine_label = engine_label
        self.assets_dir = self.output_dir / "mock-assets"
        self.assets_dir.mkdir(parents=True, exist_ok=True)

    def doctor(self) -> ProviderHealth:
        return ProviderHealth(
            provider=self.provider_name,
            ok=True,
            available=True,
            authenticated=True,
            messages=[f"{self.engine_label} is running in mock mode."],
            metadata={"mock": True},
        )

    def submit(self, prompt: str, mode: str, assets: list[str]) -> VideoSubmission:
        job_id = f"{self.provider_name}-{mode}-{abs(hash(prompt)) % 1000000}"
        target = self.assets_dir / f"{job_id}.json"
        target.write_text(
            json.dumps(
                {
                    "job_id": job_id,
                    "provider": self.provider_name,
                    "mode": mode,
                    "prompt": prompt,
                    "assets": assets,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return VideoSubmission(
            job_id=job_id,
            provider=self.provider_name,
            accepted=True,
            raw={"mock_path": str(target)},
        )

    def poll(self, job_id: str) -> VideoJobState:
        return VideoJobState(job_id=job_id, provider=self.provider_name, status="done")

    def download(self, job_id: str) -> dict[str, object]:
        target = self.assets_dir / f"{job_id}.json"
        return {"paths": [str(target)]}

    def cancel(self, job_id: str) -> None:
        return None

    def normalize(self, result: dict[str, object]) -> dict[str, object]:
        return {"paths": result.get("paths", [])}
