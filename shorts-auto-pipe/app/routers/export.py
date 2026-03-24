"""
Export Router — SRT, 프로젝트 JSON, CapCut 프로젝트 내보내기
"""
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from typing import Optional
import json, os, shutil, zipfile, uuid, time
from pathlib import Path

from .project import _load, _save
from ..config import CAPCUT_PACKAGES, MP3_OUTPUT_DIR, VIDEO_OUTPUT_DIR, RENDERED_DIR

router = APIRouter(prefix="/api/v1/projects/{pid}/export", tags=["Export"])


@router.post("/project-json")
async def export_project_json(pid: str):
    """프로젝트 전체 데이터를 JSON으로 내보내기"""
    p = _load(pid)
    content = p.model_dump_json(indent=2)
    return Response(
        content=content,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="project_{pid}.json"'}
    )


@router.post("/capcut")
async def export_capcut(pid: str):
    """CapCut 호환 프로젝트 폴더 생성"""
    p = _load(pid)
    vid = p.source.video_id

    # 출력 폴더
    export_id = f"{pid}_{int(time.time())}"
    export_dir = CAPCUT_PACKAGES / export_id
    export_dir.mkdir(parents=True, exist_ok=True)

    # 에셋 복사
    assets_copied = {"images": 0, "videos": 0, "audio": 0, "srt": 0}

    # 1. 오디오
    mp3 = MP3_OUTPUT_DIR / f"{vid}.mp3"
    if mp3.exists():
        shutil.copy2(mp3, export_dir / "narration.mp3")
        assets_copied["audio"] += 1

    # 2. 영상
    video = VIDEO_OUTPUT_DIR / f"{vid}.mp4"
    if video.exists():
        shutil.copy2(video, export_dir / "source_video.mp4")
        assets_copied["videos"] += 1

    # 렌더된 영상
    rendered = RENDERED_DIR / f"{vid}_shorts.mp4"
    if rendered.exists():
        shutil.copy2(rendered, export_dir / "rendered_shorts.mp4")
        assets_copied["videos"] += 1

    # 3. SRT 자막 생성
    sentences = []
    for ch in p.script.chapters:
        sentences.extend(ch.sentences)

    if sentences:
        srt_lines = []
        for i, s in enumerate(sentences, 1):
            start = _fmt_srt(s.start_time)
            end = _fmt_srt(s.end_time)
            text = s.text.replace('[나레이션] ', '').replace('[자막] ', '')
            srt_lines.append(f"{i}\n{start} --> {end}\n{text}\n")
        (export_dir / "subtitles.srt").write_text("\n".join(srt_lines), encoding="utf-8")
        assets_copied["srt"] += 1

    # 4. 프로젝트 메타데이터
    meta = {
        "project_name": p.name,
        "source_url": p.source.url,
        "resolution": f"{p.render_settings.width}x{p.render_settings.height}",
        "fps": p.render_settings.fps,
        "tts_engine": p.tts.engine,
        "tts_voice": p.tts.voice_id,
        "subtitle_style": p.subtitles.global_style.model_dump(),
        "scenes": [s.model_dump() for s in p.scenes],
        "created_at": p.created_at,
    }
    (export_dir / "project_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    # 5. CapCut draft_content.json 생성
    draft = _generate_capcut_draft(p, export_dir)
    (export_dir / "draft_content.json").write_text(
        json.dumps(draft, ensure_ascii=False, indent=2), encoding="utf-8")

    # 6. ZIP 생성
    zip_path = CAPCUT_PACKAGES / f"{export_id}.zip"
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(export_dir):
            for f in files:
                fp = Path(root) / f
                zf.write(fp, fp.relative_to(export_dir))

    return {
        "status": "ok",
        "export_id": export_id,
        "path": str(export_dir),
        "zip_path": str(zip_path),
        "assets": assets_copied,
        "download_url": f"/api/v1/projects/{pid}/export/capcut/download?export_id={export_id}",
    }


@router.get("/capcut/download")
async def download_capcut(pid: str, export_id: str):
    zip_path = CAPCUT_PACKAGES / f"{export_id}.zip"
    if not zip_path.exists():
        raise HTTPException(404, "패키지 없음. 먼저 /export/capcut을 실행하세요.")
    return FileResponse(str(zip_path), media_type="application/zip",
                        filename=f"capcut_project_{pid}.zip")


def _generate_capcut_draft(p, export_dir: Path) -> dict:
    """CapCut draft_content.json 생성 (간소화)"""
    duration_us = int(p.render_settings.fps * 1_000_000)  # default 30초

    # 문장 → 자막 트랙
    sentences = []
    for ch in p.script.chapters:
        sentences.extend(ch.sentences)

    text_segments = []
    for i, s in enumerate(sentences):
        start_us = int(s.start_time * 1_000_000)
        end_us = int(s.end_time * 1_000_000) if s.end_time > 0 else start_us + 3_000_000
        text = s.text.replace('[나레이션] ', '').replace('[자막] ', '')
        text_segments.append({
            "id": str(uuid.uuid4()),
            "type": "text",
            "target_timerange": {
                "start": start_us,
                "duration": end_us - start_us,
            },
            "content": {
                "text": text,
                "font_family": p.subtitles.global_style.font_family,
                "font_size": p.subtitles.global_style.font_size,
                "font_color": p.subtitles.global_style.color,
            }
        })

    # 오디오 트랙
    audio_segments = []
    if (export_dir / "narration.mp3").exists():
        audio_segments.append({
            "id": str(uuid.uuid4()),
            "type": "audio",
            "source": "narration.mp3",
            "target_timerange": {"start": 0, "duration": duration_us},
        })

    # 비디오 트랙
    video_segments = []
    if (export_dir / "source_video.mp4").exists():
        video_segments.append({
            "id": str(uuid.uuid4()),
            "type": "video",
            "source": "source_video.mp4",
            "target_timerange": {"start": 0, "duration": duration_us},
        })

    return {
        "version": "1.0",
        "platform": "shorts-studio",
        "canvas": {
            "width": p.render_settings.width,
            "height": p.render_settings.height,
        },
        "tracks": [
            {"type": "video", "segments": video_segments},
            {"type": "audio", "segments": audio_segments},
            {"type": "text", "segments": text_segments},
        ],
        "duration": duration_us,
    }


def _fmt_srt(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
