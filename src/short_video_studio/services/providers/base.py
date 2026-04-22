from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ...models import ProviderHealth, VideoJobState, VideoSubmission


class ProviderError(RuntimeError):
    pass


class ProviderUnavailableError(ProviderError):
    pass


class ProviderTimeoutError(ProviderError):
    pass


class ProviderQuotaError(ProviderError):
    pass


class VideoProvider(ABC):
    provider_name: str

    @abstractmethod
    def doctor(self) -> ProviderHealth:
        raise NotImplementedError

    @abstractmethod
    def submit(self, prompt: str, mode: str, assets: list[str]) -> VideoSubmission:
        raise NotImplementedError

    @abstractmethod
    def poll(self, job_id: str) -> VideoJobState:
        raise NotImplementedError

    @abstractmethod
    def download(self, job_id: str) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def cancel(self, job_id: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def normalize(self, result: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

