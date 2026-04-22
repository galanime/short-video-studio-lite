from __future__ import annotations

import json
import os
from typing import Any

import httpx

from ...config import ScriptModelEndpointConfig, ScriptModelRoutingConfig
from ...models import BriefInput, PlatformVariant
from .codex_exec import CodexExecProvider


class ScriptModelRouter:
    def __init__(
        self,
        config: ScriptModelRoutingConfig,
        enable_live_models: bool,
        client: httpx.Client | None = None,
        codex_provider: CodexExecProvider | None = None,
    ) -> None:
        self.config = config
        self.enable_live_models = enable_live_models
        self.client = client or httpx.Client(timeout=90)
        self.codex_provider = codex_provider

    def generate_script_package(self, brief: BriefInput, variants: list[PlatformVariant]) -> tuple[dict[str, Any], list[str]]:
        logs: list[str] = []
        structure_hint = self._needs_structure_reasoning(brief)
        outline_payload: dict[str, Any] | None = None
        if structure_hint:
            reasoner = self.config.get_endpoint(self.config.hard_problem_model)
            outline_payload = self._try_endpoint(reasoner, self._outline_prompt(brief), logs, stage="structure")

        primary_payload = self._try_priority(
            self.config.priority,
            self._script_prompt(brief, variants, outline_payload),
            logs,
            stage="primary",
        )
        localized_payload = self._try_priority(
            ["qwen-max-latest", "qwen-plus-latest", "deepseek-chat"],
            self._localization_prompt(brief, variants, primary_payload),
            logs,
            stage="localization",
        )

        if primary_payload:
            draft = {
                "hook": primary_payload.get("hook") or variants[0].opening_hook,
                "angle": primary_payload.get("angle") or variants[0].angle,
                "outline": primary_payload.get("outline") or (outline_payload or {}).get("outline", []),
                "script_lines": primary_payload.get("script_lines") or [],
                "call_to_action": primary_payload.get("call_to_action")
                or brief.cta
                or f"Save this script and ask about {brief.product_name or brief.topic}.",
            }
        else:
            draft = self._heuristic_draft(brief, variants)
            logs.append("heuristic-local: used because no live script model responded.")

        if localized_payload:
            titles = localized_payload.get("titles") or {}
            openings = localized_payload.get("openings") or {}
            for variant in variants:
                title = titles.get(variant.platform.value)
                opening = openings.get(variant.platform.value)
                if title:
                    variant.title = title
                if opening:
                    variant.opening_hook = opening

        return draft, logs

    def _try_priority(self, aliases: list[str], prompt: str, logs: list[str], stage: str) -> dict[str, Any] | None:
        for alias in aliases:
            endpoint = self.config.get_endpoint(alias)
            payload = self._try_endpoint(endpoint, prompt, logs, stage)
            if payload:
                return payload
        return None

    def _try_endpoint(
        self,
        endpoint: ScriptModelEndpointConfig | None,
        prompt: str,
        logs: list[str],
        stage: str,
    ) -> dict[str, Any] | None:
        if endpoint is None:
            logs.append(f"{stage}: endpoint missing, skipped.")
            return None
        if not self.enable_live_models:
            logs.append(f"{stage}: {endpoint.alias} skipped because enable_live_models=false.")
            return None
        if endpoint.provider == "codex":
            if not self.codex_provider:
                logs.append(f"{stage}: {endpoint.alias} skipped because codex provider is missing.")
                return None
            try:
                data = self.codex_provider.generate_json(prompt, model=endpoint.model)
                logs.append(f"{stage}: {endpoint.alias} accepted via codex exec.")
                return data
            except Exception as exc:
                logs.append(f"{stage}: {endpoint.alias} failed via codex exec: {exc}")
                return None

        api_key = os.getenv(endpoint.api_key_env)
        if not api_key:
            logs.append(f"{stage}: {endpoint.alias} skipped because {endpoint.api_key_env} is missing.")
            return None

        try:
            response = self.client.post(
                f"{endpoint.base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": endpoint.model,
                    "temperature": 0.7,
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "You are a merchant short-video strategist. Return JSON only. "
                                "Keep the output ready for direct operator review."
                            ),
                        },
                        {"role": "user", "content": prompt},
                    ],
                },
            )
            response.raise_for_status()
            payload = response.json()
            content = self._extract_content(payload)
            data = self._parse_json_block(content)
            logs.append(f"{stage}: {endpoint.alias} accepted.")
            return data
        except Exception as exc:
            logs.append(f"{stage}: {endpoint.alias} failed: {exc}")
            return None

    def _extract_content(self, payload: dict[str, Any]) -> str:
        content = payload["choices"][0]["message"]["content"]
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(item.get("text", "") for item in content if isinstance(item, dict))
        return json.dumps(content, ensure_ascii=False)

    def _parse_json_block(self, payload: str) -> dict[str, Any]:
        text = payload.strip()
        if text.startswith("```"):
            lines = [line for line in text.splitlines() if not line.startswith("```")]
            text = "\n".join(lines).strip()
        return json.loads(text)

    def _needs_structure_reasoning(self, brief: BriefInput) -> bool:
        keywords = ["system", "complex", "framework", "merchant", "workflow", "course"]
        haystack = f"{brief.topic} {brief.requirements} {brief.product_name} {brief.industry}".lower()
        return any(keyword in haystack for keyword in keywords)

    def _outline_prompt(self, brief: BriefInput) -> str:
        return (
            'Return JSON in the shape {"outline": ["..."], "insight": "..."}.\n'
            f"Topic: {brief.topic}\n"
            f"Product: {brief.product_name}\n"
            f"Industry: {brief.industry}\n"
            f"Requirements: {brief.requirements}\n"
            f"Audience: {brief.target_customer or brief.audience}\n"
            "Create a 4-6 point outline for a merchant-facing short-form video."
        )

    def _script_prompt(self, brief: BriefInput, variants: list[PlatformVariant], outline_payload: dict[str, Any] | None) -> str:
        variant_summary = "\n".join(f"- {variant.platform.value}: {variant.title} / {variant.angle}" for variant in variants)
        return (
            'Return JSON in the shape {"hook": "...", "angle": "...", "outline": ["..."], '
            '"script_lines": ["..."], "call_to_action": "..."}.\n'
            f"Topic: {brief.topic}\n"
            f"Product: {brief.product_name}\n"
            f"Industry: {brief.industry}\n"
            f"Selling points: {brief.selling_points}\n"
            f"Offer: {brief.offer}\n"
            f"Target customer: {brief.target_customer or brief.audience}\n"
            f"Tone: {brief.tone}\n"
            f"Duration: {brief.duration_seconds} seconds\n"
            f"CTA: {brief.cta}\n"
            f"Platforms:\n{variant_summary}\n"
            f"Structure hint: {json.dumps(outline_payload or {}, ensure_ascii=False)}\n"
            "Write a merchant-ready short video script that can directly support conversion."
        )

    def _localization_prompt(
        self,
        brief: BriefInput,
        variants: list[PlatformVariant],
        primary_payload: dict[str, Any] | None,
    ) -> str:
        variant_summary = [variant.platform.value for variant in variants]
        return (
            'Return JSON in the shape {"titles": {"douyin": "...", "xiaohongshu": "..."}, '
            '"openings": {"douyin": "...", "xiaohongshu": "..."}}.\n'
            f"Topic: {brief.topic}\n"
            f"Product: {brief.product_name}\n"
            f"Offer: {brief.offer}\n"
            f"Draft: {json.dumps(primary_payload or {}, ensure_ascii=False)}\n"
            f"Platforms: {variant_summary}\n"
            "Localize the hook and title while keeping the main conclusion stable."
        )

    def _heuristic_draft(self, brief: BriefInput, variants: list[PlatformVariant]) -> dict[str, Any]:
        product_name = brief.product_name or brief.topic
        hook = variants[0].opening_hook if variants else f"Understand {product_name} in under 30 seconds."
        selling_points = brief.selling_points[:3] or [brief.requirements or brief.topic]
        outline = [
            f"Start with the main reason {product_name} matters to the buyer.",
            f"Explain the strongest proof points: {', '.join(selling_points)}.",
            f"Show the simplest next action for {brief.target_customer or brief.audience}.",
            f"Close with the merchant CTA: {brief.cta or 'save and contact the merchant'}.",
        ]
        script_lines = [
            hook,
            f"This product is built for {brief.target_customer or brief.audience}.",
            f"The strongest reasons to buy are: {', '.join(selling_points)}.",
            f"Offer: {brief.offer or 'No limited offer configured yet.'}",
            brief.cta or f"Save this workflow and ask about {product_name} today.",
        ]
        return {
            "hook": hook,
            "angle": variants[0].angle if variants else "merchant proof + simple explanation + CTA",
            "outline": outline,
            "script_lines": script_lines,
            "call_to_action": brief.cta or f"Save this script and contact the merchant about {product_name}.",
        }
