"""
ElevenLabs TTS Provider — 고품질 다국어 TTS
API 문서: https://docs.elevenlabs.io/api-reference
"""
import requests
from typing import List
from . import TTSProvider, VoiceInfo
from ...config import load_tts_config


API_BASE = "https://api.elevenlabs.io/v1"


class ElevenLabsProvider(TTSProvider):
    engine_name = "elevenlabs"
    supports_speed = True
    supports_pitch = False
    supports_emotion = True  # stability/similarity 파라미터
    requires_api_key = True

    def _get_key(self) -> str:
        cfg = load_tts_config()
        return cfg.get("elevenlabs", {}).get("api_key", "")

    def is_configured(self) -> bool:
        return bool(self._get_key())

    def get_options_schema(self) -> dict:
        return {
            "speed": {"type": "range", "min": 0.5, "max": 2.0, "default": 1.0, "step": 0.05},
            "stability": {"type": "range", "min": 0.0, "max": 1.0, "default": 0.5, "step": 0.05,
                          "label": "안정성"},
            "similarity_boost": {"type": "range", "min": 0.0, "max": 1.0, "default": 0.75, "step": 0.05,
                                  "label": "유사도"},
        }

    async def list_voices(self, language: str = "ko") -> List[VoiceInfo]:
        key = self._get_key()
        if not key:
            return []
        try:
            resp = requests.get(
                f"{API_BASE}/voices",
                headers={"xi-api-key": key},
                timeout=10,
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            print(f"[ElevenLabs] voice list 실패: {e}")
            return []

        result = []
        for v in data.get("voices", []):
            labels = v.get("labels", {})
            gender = labels.get("gender", "unknown")
            age = labels.get("age", "unknown")
            accent = labels.get("accent", "")
            tags = [t for t in [gender, age, accent, labels.get("use_case", "")] if t]

            result.append(VoiceInfo(
                voice_id=v["voice_id"],
                name=v["name"],
                gender=gender,
                age=age,
                language=language,
                tags=tags,
                preview_url=v.get("preview_url"),
                engine=self.engine_name,
            ))
        return result

    async def generate(self, text: str, voice_id: str,
                       output_path: str, **options) -> str:
        key = self._get_key()
        if not key:
            raise RuntimeError("ElevenLabs API 키 미설정")

        stability = options.get("stability", 0.5)
        similarity = options.get("similarity_boost", 0.75)

        payload = {
            "text": text,
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {
                "stability": stability,
                "similarity_boost": similarity,
            }
        }

        resp = requests.post(
            f"{API_BASE}/text-to-speech/{voice_id}",
            headers={"xi-api-key": key, "Content-Type": "application/json"},
            json=payload,
            timeout=60,
        )
        resp.raise_for_status()

        with open(output_path, "wb") as f:
            f.write(resp.content)
        return output_path

    async def preview(self, text: str, voice_id: str, **options) -> bytes:
        import tempfile, os
        tmp = tempfile.mktemp(suffix=".mp3")
        try:
            await self.generate(text[:200], voice_id, tmp, **options)
            with open(tmp, "rb") as f:
                return f.read()
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
