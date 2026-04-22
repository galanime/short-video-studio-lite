from __future__ import annotations

import re

from ..models import BriefInput, Platform, PlatformVariant, PublishPack, ScriptDraft, TemplatePack


class PlatformStrategyService:
    def __init__(self) -> None:
        self._template_packs = {
            pack.id: pack
            for pack in [
                TemplatePack(
                    id="merchant-single-product",
                    name="Single Product Seller",
                    summary="For ecommerce listings, product drops, and one-item campaigns.",
                    hero_angle="Lead with problem, proof, and the reason to buy now.",
                    hook_formula="Pain point + one clear promise + offer.",
                    storyboard_style="Fast product close-ups, value overlays, and purchase CTA frames.",
                    cta_style="Direct conversion CTA with urgency.",
                    target_industries=["ecommerce", "retail", "beauty", "food"],
                    tags=["#singleproduct", "#merchant", "#conversion"],
                ),
                TemplatePack(
                    id="merchant-local-store",
                    name="Local Store Promo",
                    summary="For restaurants, salons, clinics, gyms, and neighborhood stores.",
                    hero_angle="Show atmosphere, trust, and the easiest first visit reason.",
                    hook_formula="Local problem + social proof + visit incentive.",
                    storyboard_style="Storefront openers, ambience inserts, and service detail shots.",
                    cta_style="Visit now CTA with offer or booking prompt.",
                    target_industries=["local_store", "restaurant", "salon", "fitness"],
                    tags=["#localbusiness", "#storepromo", "#nearby"],
                ),
                TemplatePack(
                    id="merchant-knowledge-sales",
                    name="Knowledge Sales",
                    summary="For education, consulting, software, and trust-first selling.",
                    hero_angle="Teach one thing clearly, then convert with proof and next step.",
                    hook_formula="Unexpected fact + structured method + authority CTA.",
                    storyboard_style="Talking-head explainers, diagrams, and workflow B-roll.",
                    cta_style="Save/share CTA followed by lead capture CTA.",
                    target_industries=["education", "saas", "consulting"],
                    tags=["#knowledgesales", "#leadgen", "#expertcontent"],
                ),
            ]
        }

    def list_template_packs(self) -> list[TemplatePack]:
        return list(self._template_packs.values())

    def get_template_pack(self, template_pack_id: str | None) -> TemplatePack:
        if template_pack_id and template_pack_id in self._template_packs:
            return self._template_packs[template_pack_id]
        return self._template_packs["merchant-single-product"]

    def normalize_brief(self, brief: BriefInput) -> tuple[BriefInput, TemplatePack]:
        template_pack = self.get_template_pack(brief.template_pack_id)
        normalized = brief.model_copy(
            update={
                "template_pack_id": template_pack.id,
                "avatar_name": brief.avatar_name or template_pack.default_avatar_name,
                "duration_seconds": brief.duration_seconds or template_pack.default_duration_seconds,
                "platforms": brief.platforms or template_pack.default_platforms,
                "product_name": brief.product_name or brief.topic,
                "target_customer": brief.target_customer or brief.audience,
                "cta": brief.cta or self._default_cta(brief, template_pack),
            }
        )
        return normalized, template_pack

    def expand_brief(self, brief: BriefInput) -> list[PlatformVariant]:
        brief, template_pack = self.normalize_brief(brief)
        keywords = self._keywords(brief.topic, brief.requirements, brief.product_name, " ".join(brief.selling_points))
        merchant_focus = brief.product_name or brief.topic
        offer_text = brief.offer or "Limited-time merchant campaign"
        variants: list[PlatformVariant] = []
        for platform in brief.platforms:
            if platform == Platform.DOUYIN:
                variants.append(
                    PlatformVariant(
                        platform=platform,
                        title=f"{merchant_focus}: buy reason in 30 seconds",
                        opening_hook=f"{brief.target_customer or brief.audience}, if you need {merchant_focus}, this is the fastest way to see why it sells.",
                        angle=f"{template_pack.hero_angle} Offer: {offer_text}.",
                        caption_style="high-contrast keyword cards + countdown CTA",
                        tags=[f"#{tag}" for tag in keywords[:5]],
                    )
                )
            else:
                variants.append(
                    PlatformVariant(
                        platform=platform,
                        title=f"{merchant_focus}: what makes it worth trying",
                        opening_hook=f"Here is the plain-language version of why {merchant_focus} is useful and who should try it first.",
                        angle=f"More context, clearer proof, and a trust-first note. {template_pack.hero_angle}",
                        caption_style="notebook-style sections + clean proof points",
                        tags=[f"#{tag}" for tag in keywords[:5]],
                    )
                )
        return variants

    def build_publish_pack(self, brief: BriefInput, variants: list[PlatformVariant], script: ScriptDraft) -> PublishPack:
        brief, template_pack = self.normalize_brief(brief)
        douyin = next((item for item in variants if item.platform == Platform.DOUYIN), variants[0])
        xiaohongshu = next((item for item in variants if item.platform == Platform.XIAOHONGSHU), variants[-1])
        tags = list(dict.fromkeys(tag for variant in variants for tag in variant.tags))
        outline = script.outline[:4] or [brief.product_name or brief.topic, *brief.selling_points[:2]]
        bullet_block = "\n".join(f"- {item}" for item in outline if item)
        selling_point_line = " / ".join(brief.selling_points[:3]) or brief.requirements or brief.topic
        cta = brief.cta or script.call_to_action
        return PublishPack(
            cover_headline=douyin.title,
            cover_subheadline=brief.offer or script.hook,
            douyin_title=douyin.title,
            douyin_description=(
                f"{script.hook}\n\n"
                f"Product: {brief.product_name or brief.topic}\n"
                f"Highlights: {selling_point_line}\n"
                f"Template: {template_pack.name}\n\n"
                f"{cta}"
            ),
            xiaohongshu_title=xiaohongshu.title,
            xiaohongshu_body=(
                f"Today we break down {brief.product_name or brief.topic} for {brief.target_customer or brief.audience}.\n\n"
                f"Offer: {brief.offer or 'No limited offer configured'}\n"
                f"Key structure:\n{bullet_block}\n\n"
                f"{cta}"
            ),
            tags=tags,
        )

    def _default_cta(self, brief: BriefInput, template_pack: TemplatePack) -> str:
        product_name = brief.product_name or brief.topic
        if brief.offer:
            return f"Use the current offer for {product_name} before it expires."
        return f"Save this script and contact the merchant for the next step. Template: {template_pack.name}."

    def _keywords(self, *values: str) -> list[str]:
        words = re.findall(r"[A-Za-z0-9\u4e00-\u9fa5]{2,}", " ".join(values))
        unique: list[str] = []
        for word in words:
            clean = word.lower()
            if clean not in unique:
                unique.append(clean)
        if not unique:
            return ["merchant", "video", "conversion"]
        return unique
