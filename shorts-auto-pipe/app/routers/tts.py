"""
TTS API Router — 엔진 선택, 음성 목록, 미리듣기, 생성
"""
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel
from typing import Optional
import json

from ..services.tts.registry import get_provider, list_engines
from ..config import load_tts_config, save_tts_config

router = APIRouter(prefix="/api/v1/tts", tags=["TTS"])


# ── 엔진 목록 ────────────────────────────────────────────
@router.get("/engines")
async def get_engines():
    """사용 가능한 TTS 엔진 목록"""
    return {"engines": list_engines()}


# ── 음성 목록 ────────────────────────────────────────────
@router.get("/engines/{engine}/voices")
async def get_voices(engine: str, language: str = Query("ko")):
    """선택한 엔진의 실제 음성 목록 조회"""
    try:
        provider = get_provider(engine)
    except ValueError as e:
        raise HTTPException(400, str(e))

    if provider.requires_api_key and not provider.is_configured():
        raise HTTPException(
            400,
            f"{engine} API 키가 설정되지 않았습니다. /api/v1/tts/config에서 설정하세요."
        )

    voices = await provider.list_voices(language)
    return {
        "engine": engine,
        "language": language,
        "count": len(voices),
        "voices": [v.to_dict() for v in voices],
    }


# ── 미리듣기 ─────────────────────────────────────────────
class PreviewRequest(BaseModel):
    engine: str
    voice_id: str
    text: str = "안녕하세요. 미리듣기 테스트입니다."
    options: dict = {}

@router.post("/preview")
async def preview_voice(req: PreviewRequest):
    """선택한 음성으로 짧은 오디오 미리듣기"""
    try:
        provider = get_provider(req.engine)
    except ValueError as e:
        raise HTTPException(400, str(e))

    try:
        audio_bytes = await provider.preview(req.text, req.voice_id, **req.options)
        return Response(content=audio_bytes, media_type="audio/mpeg")
    except Exception as e:
        raise HTTPException(500, f"미리듣기 실패: {e}")


# ── TTS 생성 ─────────────────────────────────────────────
class GenerateRequest(BaseModel):
    engine: str
    voice_id: str
    text: str
    output_filename: str
    options: dict = {}

@router.post("/generate")
async def generate_tts(req: GenerateRequest):
    """TTS 오디오 생성"""
    from ..config import MP3_OUTPUT_DIR

    try:
        provider = get_provider(req.engine)
    except ValueError as e:
        raise HTTPException(400, str(e))

    output_path = str(MP3_OUTPUT_DIR / req.output_filename)
    MP3_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    try:
        path = await provider.generate(req.text, req.voice_id, output_path, **req.options)
        import os
        return {
            "status": "ok",
            "path": path,
            "size": os.path.getsize(path),
        }
    except Exception as e:
        raise HTTPException(500, f"TTS 생성 실패: {e}")


# ── API 키 설정 ──────────────────────────────────────────
class ConfigUpdateRequest(BaseModel):
    engine: str
    api_key: str

@router.put("/config")
async def update_config(req: ConfigUpdateRequest):
    """TTS 엔진 API 키 설정"""
    cfg = load_tts_config()
    if req.engine not in cfg:
        cfg[req.engine] = {}
    cfg[req.engine]["api_key"] = req.api_key
    save_tts_config(cfg)
    return {"status": "ok", "engine": req.engine, "configured": bool(req.api_key)}

@router.get("/config")
async def get_config():
    """API 키 설정 상태 (키 값은 마스킹)"""
    cfg = load_tts_config()
    masked = {}
    for engine, data in cfg.items():
        key = data.get("api_key", "")
        masked[engine] = {
            "configured": bool(key),
            "key_preview": key[:8] + "..." if len(key) > 8 else ("설정됨" if key else "미설정"),
        }
    return masked


# ── 즐겨찾기 ─────────────────────────────────────────────
_favorites_path = None

def _get_favorites_path():
    global _favorites_path
    if _favorites_path is None:
        from ..config import BASE_DIR
        _favorites_path = BASE_DIR / "tts_favorites.json"
    return _favorites_path

def _load_favorites() -> list:
    p = _get_favorites_path()
    if p.exists():
        try:
            return json.loads(p.read_text())
        except Exception:
            pass
    return []

def _save_favorites(favs: list):
    _get_favorites_path().write_text(json.dumps(favs, ensure_ascii=False, indent=2))

@router.get("/favorites")
async def get_favorites():
    return {"favorites": _load_favorites()}

class FavoriteRequest(BaseModel):
    engine: str
    voice_id: str
    voice_name: str = ""

@router.post("/favorites")
async def toggle_favorite(req: FavoriteRequest):
    favs = _load_favorites()
    key = f"{req.engine}:{req.voice_id}"
    existing = [f for f in favs if f.get("key") == key]
    if existing:
        favs = [f for f in favs if f.get("key") != key]
        action = "removed"
    else:
        favs.append({"key": key, "engine": req.engine,
                      "voice_id": req.voice_id, "name": req.voice_name})
        action = "added"
    _save_favorites(favs)
    return {"action": action, "favorites": favs}
