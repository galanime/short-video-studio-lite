from __future__ import annotations

from ..models import BriefInput, PlatformVariant, ScriptDraft
from .providers.model_router import ScriptModelRouter


class ScriptService:
    def __init__(self, router: ScriptModelRouter) -> None:
        self.router = router

    def generate(self, brief: BriefInput, variants: list[PlatformVariant]) -> ScriptDraft:
        draft_payload, logs = self.router.generate_script_package(brief, variants)
        return ScriptDraft(
            hook=draft_payload["hook"],
            angle=draft_payload["angle"],
            outline=draft_payload["outline"],
            script_lines=draft_payload["script_lines"],
            call_to_action=draft_payload["call_to_action"],
            platform_variants=variants,
            model_logs=logs,
            template_pack_id=brief.template_pack_id,
        )
