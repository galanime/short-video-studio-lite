from __future__ import annotations

import json
import shutil
from pathlib import Path

from ..models import ExportResult, JobRun, TimelineClip
from .providers.shell_runner import ShellRunner


class RenderService:
    def __init__(self, output_dir: Path, ffmpeg_path: Path | None = None, runner: ShellRunner | None = None) -> None:
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.ffmpeg_path = ffmpeg_path
        self.runner = runner or ShellRunner()

    def build_timeline(self, job: JobRun) -> list[TimelineClip]:
        timeline: list[TimelineClip] = []
        current_start = 0.0
        for shot in job.generated_shots:
            source_line = (
                next((item.source_line for item in job.storyboard.shots if item.shot_id == shot.shot_id), "")
                if job.storyboard
                else ""
            )
            duration = (
                next((item.duration_seconds for item in job.storyboard.shots if item.shot_id == shot.shot_id), 4)
                if job.storyboard
                else 4
            )
            timeline.append(
                TimelineClip(
                    track="avatar" if "jimeng" in shot.provider else "broll",
                    source_shot_id=shot.shot_id,
                    start_seconds=current_start,
                    duration_seconds=duration,
                    transition="slide" if current_start else "cut",
                    effect="keyword-glow" if current_start else "hero-zoom",
                    caption=source_line or shot.prompt,
                )
            )
            current_start += duration
        return timeline

    def export(self, job: JobRun, label: str = "publish") -> ExportResult:
        export_dir = self.output_dir / "exports" / job.id / label
        export_dir.mkdir(parents=True, exist_ok=True)

        manifest_path = export_dir / "render-manifest.json"
        manifest_path.write_text(json.dumps(job.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
        (export_dir / "timeline.srt").write_text(self._timeline_to_srt(job), encoding="utf-8")
        (export_dir / "cover-copy.txt").write_text(self._cover_copy(job), encoding="utf-8")
        (export_dir / "provider-logs.txt").write_text("\n".join(job.provider_logs), encoding="utf-8")

        if job.publish_pack:
            (export_dir / "publish-pack.json").write_text(
                json.dumps(job.publish_pack.model_dump(mode="json"), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            (export_dir / "publish-pack.md").write_text(self._publish_markdown(job), encoding="utf-8")

        media_candidates = self.collect_real_mp4_paths(job)
        if not media_candidates:
            mock_manifest_path = export_dir / "mock-export.json"
            mock_manifest_path.write_text(
                json.dumps(
                    {
                        "job_id": job.id,
                        "mode": "mock_export",
                        "shots": [shot.model_dump(mode="json") for shot in job.generated_shots],
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            return ExportResult(
                job_id=job.id,
                export_dir=str(export_dir),
                manifest_path=str(manifest_path),
                mp4_path=None,
                notes=[
                    "Mock export completed without a rendered MP4.",
                    "This export is suitable for Lite demos and release screenshots.",
                ],
            )

        ffmpeg_binary = self._resolve_ffmpeg()
        if not ffmpeg_binary:
            raise ValueError("ffmpeg_not_configured")

        final_mp4 = export_dir / "final.mp4"
        ffmpeg_command = self._build_ffmpeg_command(ffmpeg_binary, media_candidates, final_mp4)
        ffmpeg_result = self.runner.run(ffmpeg_command, timeout_seconds=600)
        if ffmpeg_result.code != 0:
            raise ValueError(ffmpeg_result.stderr or ffmpeg_result.stdout or "ffmpeg_export_failed")
        if not final_mp4.exists() or final_mp4.stat().st_size == 0:
            raise ValueError("ffmpeg_did_not_create_final_mp4")

        return ExportResult(
            job_id=job.id,
            export_dir=str(export_dir),
            manifest_path=str(manifest_path),
            mp4_path=str(final_mp4),
            notes=[
                "Rendered MP4 export completed.",
                f"Concatenated {len(media_candidates)} local MP4 assets with FFmpeg.",
            ],
        )

    def collect_real_mp4_paths(self, job: JobRun) -> list[Path]:
        if not job.generated_shots:
            raise ValueError("job_has_no_generated_shots")
        media_paths: list[Path] = []
        problems: list[str] = []
        dry_run_only = True
        for shot in job.generated_shots:
            if shot.dry_run or shot.provider.startswith("mock"):
                continue
            dry_run_only = False
            if shot.status != "done":
                problems.append(f"{shot.shot_id}:status={shot.status}")
                continue
            if not shot.local_path:
                problems.append(f"{shot.shot_id}:missing_local_path")
                continue
            candidate = Path(shot.local_path)
            if candidate.suffix.lower() != ".mp4":
                problems.append(f"{shot.shot_id}:not_mp4")
                continue
            if not candidate.exists():
                problems.append(f"{shot.shot_id}:missing_file")
                continue
            media_paths.append(candidate)
        if problems and not dry_run_only:
            raise ValueError("export_requires_real_mp4_assets:" + ",".join(problems))
        return media_paths

    def create_placeholder_asset(self, job_id: str, shot_id: str, provider: str, prompt: str) -> str:
        target = self.output_dir / "placeholders" / job_id
        target.mkdir(parents=True, exist_ok=True)
        file_path = target / f"{shot_id}-{provider}.json"
        file_path.write_text(
            json.dumps({"shot_id": shot_id, "provider": provider, "prompt": prompt}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return str(file_path)

    def _resolve_ffmpeg(self) -> str | None:
        if self.ffmpeg_path and self.ffmpeg_path.exists():
            return str(self.ffmpeg_path)
        return shutil.which("ffmpeg")

    def _build_ffmpeg_command(self, ffmpeg_binary: str, media_candidates: list[Path], output_path: Path) -> list[str]:
        command = [ffmpeg_binary, "-y"]
        filter_segments: list[str] = []
        concat_inputs: list[str] = []

        for index, path in enumerate(media_candidates):
            command.extend(["-i", str(path)])
            video_label = f"v{index}"
            filter_segments.append(
                f"[{index}:v]"
                "scale=1080:1920:force_original_aspect_ratio=decrease,"
                "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=black,"
                "fps=30,format=yuv420p"
                f"[{video_label}]"
            )
            concat_inputs.append(f"[{video_label}]")

        if len(media_candidates) == 1:
            filter_complex = ";".join([*filter_segments, f"{concat_inputs[0]}null[vout]"])
        else:
            filter_complex = ";".join(
                [*filter_segments, f"{''.join(concat_inputs)}concat=n={len(media_candidates)}:v=1:a=0[vout]"]
            )

        command.extend(
            [
                "-filter_complex",
                filter_complex,
                "-map",
                "[vout]",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "20",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(output_path),
            ]
        )
        return command

    def _timeline_to_srt(self, job: JobRun) -> str:
        lines: list[str] = []
        for index, clip in enumerate(job.timeline, start=1):
            start = self._format_srt_time(clip.start_seconds)
            end = self._format_srt_time(clip.start_seconds + clip.duration_seconds)
            lines.extend([str(index), f"{start} --> {end}", clip.caption, ""])
        return "\n".join(lines).strip() + "\n" if lines else ""

    def _format_srt_time(self, seconds: float) -> str:
        total_ms = max(int(seconds * 1000), 0)
        hours, remainder = divmod(total_ms, 3_600_000)
        minutes, remainder = divmod(remainder, 60_000)
        secs, ms = divmod(remainder, 1000)
        return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"

    def _cover_copy(self, job: JobRun) -> str:
        if not job.publish_pack:
            return ""
        return "\n".join(
            [
                f"Cover headline: {job.publish_pack.cover_headline}",
                f"Cover subheadline: {job.publish_pack.cover_subheadline}",
            ]
        )

    def _publish_markdown(self, job: JobRun) -> str:
        if not job.publish_pack:
            return ""
        publish_pack = job.publish_pack
        return (
            "# Publish Pack\n"
            f"## Douyin Title\n{publish_pack.douyin_title}\n\n"
            f"## Douyin Description\n{publish_pack.douyin_description}\n\n"
            f"## Xiaohongshu Title\n{publish_pack.xiaohongshu_title}\n\n"
            f"## Xiaohongshu Body\n{publish_pack.xiaohongshu_body}\n\n"
            f"## Tags\n{' '.join(publish_pack.tags)}\n"
        )
