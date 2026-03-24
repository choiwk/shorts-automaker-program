"""
TTS 엔진 레지스트리 — Provider 인스턴스 관리
"""
from . import TTSProvider
from .edge_tts_provider import EdgeTTSProvider
from .elevenlabs_provider import ElevenLabsProvider
from .gemini_provider import GeminiTTSProvider
from .typecast_provider import TypecastProvider


_providers: dict[str, TTSProvider] = {
    "edge-tts":   EdgeTTSProvider(),
    "elevenlabs": ElevenLabsProvider(),
    "gemini":     GeminiTTSProvider(),
    "typecast":   TypecastProvider(),
}


def get_provider(engine: str) -> TTSProvider:
    p = _providers.get(engine)
    if not p:
        raise ValueError(f"Unknown TTS engine: {engine}. Available: {list(_providers.keys())}")
    return p


def list_engines() -> list[dict]:
    result = []
    for name, p in _providers.items():
        result.append({
            "engine": name,
            "name": p.engine_name,
            "configured": p.is_configured(),
            "requires_api_key": p.requires_api_key,
            "options": p.get_options_schema(),
        })
    return result
