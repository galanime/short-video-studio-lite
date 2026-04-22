from __future__ import annotations

import hashlib
import platform
import uuid
from datetime import UTC, datetime, timedelta

from ..config import LicenseConfig
from ..models import LicenseEdition, LicenseMode, LicenseStatus


class LicenseService:
    def __init__(self, config: LicenseConfig) -> None:
        self.config = config

    def status(self) -> LicenseStatus:
        machine_fingerprint = self._machine_fingerprint()
        feature_flags = self._feature_flags()
        notes: list[str] = []
        expires_at = self.config.expires_at
        active = True

        if self.config.mode == LicenseMode.TRIAL:
            started_at = self._parse_iso(self.config.trial_started_at) or datetime.now(UTC)
            expiry = started_at + timedelta(days=14)
            expires_at = expires_at or expiry.isoformat()
            active = expiry >= datetime.now(UTC)
            notes.append("Trial license is active." if active else "Trial license has expired.")
        elif self.config.mode == LicenseMode.COMMUNITY:
            notes.append("Community mode is active. Live providers are disabled.")
        else:
            notes.append("Licensed mode is active.")

        if self.config.allowed_machines and machine_fingerprint not in self.config.allowed_machines:
            active = False
            notes.append("This machine is not bound to the active license.")
        else:
            notes.append("Machine fingerprint is accepted.")

        return LicenseStatus(
            edition=self.config.edition,
            mode=self.config.mode,
            active=active,
            machine_fingerprint=machine_fingerprint,
            expires_at=expires_at,
            issued_to=self.config.issued_to,
            feature_flags=feature_flags,
            notes=notes,
        )

    def feature_enabled(self, feature: str) -> bool:
        return self.status().feature_flags.get(feature, False)

    def assert_feature(self, feature: str) -> None:
        status = self.status()
        if not status.active or not status.feature_flags.get(feature, False):
            raise PermissionError(f"feature_not_available:{feature}")

    def _feature_flags(self) -> dict[str, bool]:
        defaults = {
            "real_providers": self.config.edition == LicenseEdition.PRO and self.config.mode != LicenseMode.COMMUNITY,
            "batch_jobs": self.config.edition == LicenseEdition.PRO,
            "approval_flow": True,
            "benchmarks": True,
            "template_packs": True,
        }
        defaults.update(self.config.feature_overrides)
        return defaults

    def _machine_fingerprint(self) -> str:
        seed = f"{platform.node()}::{platform.platform()}::{uuid.getnode()}"
        return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]

    def _parse_iso(self, raw: str | None) -> datetime | None:
        if not raw:
            return None
        try:
            return datetime.fromisoformat(raw)
        except ValueError:
            return None
