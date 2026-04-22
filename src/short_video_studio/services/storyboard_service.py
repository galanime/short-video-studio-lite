from __future__ import annotations

from ..models import AvatarProfile, GenerationEngine, ScriptDraft, ShotPlan, Storyboard


class StoryboardService:
    def generate(self, script: ScriptDraft, avatar: AvatarProfile) -> Storyboard:
        shots: list[ShotPlan] = []
        lines = script.script_lines or [script.hook, script.call_to_action]
        for index, line in enumerate(lines):
            needs_avatar = index % 2 == 0
            prompt = (
                f"Talking-head merchant host {avatar.name}, vertical video, emphasize: {line}."
                if needs_avatar
                else f"Commercial b-roll, product or store context, emphasize: {line}."
            )
            shots.append(
                ShotPlan(
                    title=f"Shot {index + 1}",
                    kind="avatar" if needs_avatar else "broll",
                    prompt=prompt,
                    duration_seconds=5 if needs_avatar else 4,
                    needs_avatar=needs_avatar,
                    preferred_engine=GenerationEngine.JIMENG_WEB if needs_avatar else GenerationEngine.VOLCENGINE_API,
                    fallback_engine=None if needs_avatar else GenerationEngine.JIMENG_WEB,
                    source_line=line,
                    notes=[
                        "Keep the first 3 seconds information-dense.",
                        "Make the CTA readable without audio.",
                    ],
                )
            )
        return Storyboard(
            style_direction="Merchant-first vertical video: clean brand surfaces, large proof text, quick transitions.",
            render_notes=[
                "Use subtitle cards on all spoken shots.",
                "Keep B-roll short and benefit-led.",
                "Reserve the final beat for offer + CTA.",
            ],
            shots=shots,
        )
