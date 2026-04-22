from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class JimengTaskSnapshot:
    status: str
    download_url: str | None = None


class JimengWebSiteAdapter:
    def __init__(self, config) -> None:
        self.config = config

    def is_logged_in(self, page) -> bool:
        if self._has_login_gate(page):
            return False
        for selector in self.config.logged_in_selectors:
            try:
                if page.locator(selector).first.is_visible(timeout=1000):
                    return True
            except Exception:
                continue
        prompt_locator = self._largest_visible_locator(page, self.config.prompt_selectors)
        return prompt_locator is not None and not self._has_login_gate(page)

    def _has_login_gate(self, page) -> bool:
        gate_selectors = [
            "button:has-text('登录')",
            "text=同意协议后前往登录",
            "text=开启即梦",
        ]
        for selector in gate_selectors:
            try:
                locator = page.locator(selector).first
                if locator.is_visible(timeout=500):
                    return True
            except Exception:
                continue
        return False

    def open_creation_page(self, page) -> None:
        page.goto(self.config.create_url, wait_until="domcontentloaded")
        self.prepare_creation_page(page)

    def prepare_creation_page(self, page) -> None:
        self.accept_consent_if_present(page, timeout_ms=1500)
        self.open_login_gate_if_present(page)
        self.ensure_video_mode(page)

    def ensure_video_mode(self, page) -> None:
        selectors = [
            "text=视频生成 Seedance 2.0 Seedance 2.0 即刻想象",
            "text=视频生成 Seedance 2.0",
        ]
        for selector in selectors:
            try:
                locator = page.locator(selector)
                count = locator.count()
                for index in range(count):
                    candidate = locator.nth(index)
                    if not candidate.is_visible(timeout=500):
                        continue
                    candidate.click()
                    page.wait_for_timeout(1200)
                    return
            except Exception:
                continue

    def submit_generation(self, page, prompt: str) -> None:
        self.prepare_creation_page(page)
        prompt_box = self._largest_visible_locator(page, self.config.prompt_selectors)
        if prompt_box is None:
            raise RuntimeError("JiMeng Web prompt input was not found.")

        tag_name = ""
        is_contenteditable = False
        try:
            tag_name = (prompt_box.evaluate("(el) => el.tagName") or "").lower()
            is_contenteditable = bool(prompt_box.evaluate("(el) => el.getAttribute('contenteditable') === 'true'"))
        except Exception:
            tag_name = ""

        prompt_box.click()
        if is_contenteditable or tag_name == "div":
            try:
                prompt_box.evaluate("(el) => { el.innerHTML = '<p></p>'; }")
            except Exception:
                pass
            page.keyboard.press("Control+A")
            page.keyboard.insert_text(prompt)
        else:
            prompt_box.fill(prompt)

        page.wait_for_timeout(2000)
        self.accept_consent_if_present(page, timeout_ms=1500)

        submit_button = self._closest_actionable_locator(
            page,
            self.config.submit_selectors,
            prompt_box,
            timeout_ms=12000,
        )
        if submit_button is None:
            raise RuntimeError("JiMeng Web submit button was not found.")
        submit_button.click()
        page.wait_for_timeout(1000)

        if self.accept_consent_if_present(page, timeout_ms=5000):
            page.wait_for_timeout(800)
            submit_button = self._closest_actionable_locator(
                page,
                self.config.submit_selectors,
                prompt_box,
                timeout_ms=8000,
            )
            if submit_button is None:
                raise RuntimeError("JiMeng Web consent was accepted, but no submit button remained actionable.")
            submit_button.click()

    def accept_consent_if_present(self, page, timeout_ms: int = 1200) -> bool:
        consent_selectors = [
            "button[class*='agree-button']",
            "button:has-text('同意')",
            "button:has-text('继续')",
            "button:has-text('确认')",
        ]
        deadline = page.evaluate("(timeout) => Date.now() + timeout", timeout_ms)
        while page.evaluate("() => Date.now()") < deadline:
            for selector in consent_selectors:
                try:
                    locator = page.locator(selector)
                    count = locator.count()
                    for index in range(count):
                        candidate = locator.nth(index)
                        if candidate.is_visible(timeout=500):
                            candidate.click()
                            page.wait_for_timeout(800)
                            return True
                except Exception:
                    continue
            page.wait_for_timeout(300)
        return False

    def open_login_gate_if_present(self, page) -> bool:
        login_selectors = [
            "button:has-text('登录')",
            "text=前往登录",
            "text=立即登录",
        ]
        for selector in login_selectors:
            try:
                locator = page.locator(selector).first
                if locator.is_visible(timeout=500):
                    locator.click()
                    page.wait_for_timeout(800)
                    return True
            except Exception:
                continue
        return False

    def find_task(self, page, prompt_excerpt: str, source_url: str | None = None) -> JimengTaskSnapshot:
        page.goto(source_url or self.config.history_url, wait_until="domcontentloaded")
        content = page.content()
        status = self._infer_status(content)
        if prompt_excerpt and prompt_excerpt not in content:
            status = "processing"

        download_url = None
        for selector in self.config.result_video_selectors:
            try:
                locator = page.locator(selector).first
                if locator.count() == 0:
                    continue
                href = locator.get_attribute("href") or locator.get_attribute("src")
                if href:
                    download_url = href
                    break
            except Exception:
                continue
        return JimengTaskSnapshot(status=status, download_url=download_url)

    def download_task_media(self, page, target_dir: Path) -> list[str]:
        target_dir.mkdir(parents=True, exist_ok=True)
        download_button = self._largest_visible_locator(page, self.config.download_selectors)
        if download_button is None:
            return []
        with page.expect_download(timeout=15000) as download_info:
            download_button.click()
        download = download_info.value
        target = target_dir / download.suggested_filename
        download.save_as(str(target))
        return [str(target)]

    def _first_visible_locator(self, page, selectors: list[str]):
        for selector in selectors:
            try:
                locator = page.locator(selector)
                count = locator.count()
                for index in range(count):
                    candidate = locator.nth(index)
                    if candidate.is_visible(timeout=1000):
                        return candidate
            except Exception:
                continue
        return None

    def _largest_visible_locator(self, page, selectors: list[str]):
        best_candidate = None
        best_area = -1.0
        for selector in selectors:
            try:
                locator = page.locator(selector)
                count = locator.count()
                for index in range(count):
                    candidate = locator.nth(index)
                    if not candidate.is_visible(timeout=1000):
                        continue
                    box = candidate.bounding_box() or {}
                    area = float(box.get("width", 0.0)) * float(box.get("height", 0.0))
                    if area > best_area:
                        best_area = area
                        best_candidate = candidate
            except Exception:
                continue
        return best_candidate

    def _closest_actionable_locator(self, page, selectors: list[str], anchor, timeout_ms: int = 5000):
        anchor_box = self._safe_box(anchor)
        deadline = page.evaluate("(timeout) => Date.now() + timeout", timeout_ms)
        while page.evaluate("() => Date.now()") < deadline:
            best_candidate = None
            best_score = None
            for selector in selectors:
                try:
                    locator = page.locator(selector)
                    count = locator.count()
                    for index in range(count):
                        candidate = locator.nth(index)
                        if not candidate.is_visible(timeout=500):
                            continue
                        try:
                            enabled = candidate.is_enabled(timeout=500)
                        except Exception:
                            enabled = True
                        if not enabled:
                            continue
                        candidate_box = self._safe_box(candidate)
                        if not anchor_box or not candidate_box:
                            return candidate
                        dx = abs(float(candidate_box["x"]) - float(anchor_box["x"]))
                        dy = abs(float(candidate_box["y"]) - float(anchor_box["y"]))
                        score = dy + (dx * 0.1)
                        if best_score is None or score < best_score:
                            best_score = score
                            best_candidate = candidate
                except Exception:
                    continue
            if best_candidate is not None:
                return best_candidate
            page.wait_for_timeout(500)
        return None

    def _safe_box(self, locator) -> dict[str, float] | None:
        try:
            box = locator.bounding_box()
        except Exception:
            box = None
        if not box:
            return None
        return {
            "x": float(box.get("x", 0.0)),
            "y": float(box.get("y", 0.0)),
            "width": float(box.get("width", 0.0)),
            "height": float(box.get("height", 0.0)),
        }

    def _infer_status(self, html: str) -> str:
        lowered = html.lower()
        if any(token in lowered for token in ("下载", "download", ".mp4", "完成", "success")):
            return "done"
        if any(token in lowered for token in ("失败", "error", "retry")):
            return "failed"
        return "processing"
