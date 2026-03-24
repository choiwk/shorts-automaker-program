"""
Subtitle Style Router — 자막 스타일 편집, SRT 생성
"""
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from typing import Optional, Dict, Any

from ..models.project import SubtitleStyle
from .project import _load, _save

router = APIRouter(prefix="/api/v1/projects/{pid}/subtitles", tags=["Subtitles"])


@router.get("/style")
async def get_style(pid: str):
    p = _load(pid)
    return p.subtitles.model_dump()


@router.put("/style")
async def update_global_style(pid: str, style: dict):
    p = _load(pid)
    for k, v in style.items():
        if hasattr(p.subtitles.global_style, k):
            setattr(p.subtitles.global_style, k, v)
    p.touch()
    _save(p)
    return p.subtitles.model_dump()


@router.put("/style/{sid}")
async def set_override(pid: str, sid: str, overrides: dict):
    """개별 자막 스타일 오버라이드"""
    p = _load(pid)
    p.subtitles.per_subtitle_overrides[sid] = overrides
    p.touch()
    _save(p)
    return {"status": "ok", "overrides": p.subtitles.per_subtitle_overrides}


@router.delete("/style/{sid}")
async def remove_override(pid: str, sid: str):
    p = _load(pid)
    p.subtitles.per_subtitle_overrides.pop(sid, None)
    p.touch()
    _save(p)
    return {"status": "ok"}


@router.get("/srt")
async def generate_srt(pid: str):
    """프로젝트에서 SRT 자막 파일 생성"""
    p = _load(pid)
    sentences = []
    for ch in p.script.chapters:
        sentences.extend(ch.sentences)

    if not sentences:
        raise HTTPException(400, "문장 없음")

    srt_lines = []
    for i, s in enumerate(sentences, 1):
        start = _format_srt_time(s.start_time)
        end = _format_srt_time(s.end_time)
        text = s.text.replace('[나레이션] ', '').replace('[자막] ', '')
        srt_lines.append(f"{i}\n{start} --> {end}\n{text}\n")

    srt_content = "\n".join(srt_lines)
    return Response(
        content=srt_content,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{p.source.video_id or p.id}.srt"'}
    )


PRESETS = {
    "default": {"font_family": "Noto Sans KR", "font_size": 48, "font_weight": 700,
                "color": "#FFFFFF", "outline_enabled": True, "outline_color": "#000000",
                "outline_width": 2, "background_enabled": True, "background_color": "rgba(0,0,0,0.5)",
                "position": "bottom"},
    "capcut": {"font_family": "Noto Sans KR", "font_size": 40, "font_weight": 700,
               "color": "#FFFFFF", "outline_enabled": True, "outline_color": "#000000",
               "outline_width": 3, "background_enabled": True, "background_color": "rgba(0,0,0,0.8)",
               "background_padding": 10, "position": "bottom"},
    "minimal": {"font_family": "Pretendard", "font_size": 36, "font_weight": 500,
                "color": "#FFFFFF", "outline_enabled": False, "outline_width": 0,
                "background_enabled": False, "position": "bottom"},
    "bold": {"font_family": "Noto Sans KR", "font_size": 56, "font_weight": 900,
             "color": "#FFD700", "outline_enabled": True, "outline_color": "#000000",
             "outline_width": 4, "background_enabled": False, "position": "center"},
}

@router.get("/presets")
async def get_presets():
    return {"presets": PRESETS}

@router.post("/presets/{name}")
async def apply_preset(pid: str, name: str):
    if name not in PRESETS:
        raise HTTPException(404, f"프리셋 {name} 없음. 사용 가능: {list(PRESETS.keys())}")
    p = _load(pid)
    for k, v in PRESETS[name].items():
        if hasattr(p.subtitles.global_style, k):
            setattr(p.subtitles.global_style, k, v)
    p.touch()
    _save(p)
    return {"status": "ok", "style": p.subtitles.global_style.model_dump()}


def _format_srt_time(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
