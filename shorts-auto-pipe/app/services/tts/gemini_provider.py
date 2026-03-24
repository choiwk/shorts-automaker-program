"""
Gemini (Google Cloud) TTS Provider
API: https://cloud.google.com/text-to-speech/docs/reference/rest
"""
import requests, base64
from typing import List
from . import TTSProvider, VoiceInfo
from ...config import load_tts_config


API_URL = "https://texttospeech.googleapis.com/v1"


class GeminiTTSProvider(TTSProvider):
    engine_name = "gemini"
    supports_speed = True
    supports_pitch = True
    supports_emotion = False
    requires_api_key = True

    def _get_key(self) -> str:
        cfg = load_tts_config()
        return cfg.get("gemini", {}).get("api_key", "")

    def is_configured(self) -> bool:
        return bool(self._get_key())

    def get_options_schema(self) -> dict:
        return {
            "speed": {"type": "range", "min": 0.25, "max": 4.0, "default": 1.0, "step": 0.1},
            "pitch": {"type": "range", "min": -20.0, "max": 20.0, "default": 0.0, "step": 0.5,
                      "label": "피치"},
        }

    async def list_voices(self, language: str = "ko") -> List[VoiceInfo]:
        key = self._get_key()
        if not key:
            return []

        lang_code = {"ko": "ko-KR", "en": "en-US", "ja": "ja-JP"}.get(language, f"{language}-{language.upper()}")

        try:
            resp = requests.get(
                f"{API_URL}/voices",
                params={"key": key, "languageCode": lang_code},
                timeout=10,
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            print(f"[Gemini TTS] voice list 실패: {e}")
            return []

        result = []
        for v in data.get("voices", []):
            name = v["name"]
            gender_raw = v.get("ssmlGender", "NEUTRAL")
            gender = {"MALE": "male", "FEMALE": "female"}.get(gender_raw, "unknown")
            tags = [gender]
            if "Wavenet" in name:
                tags.append("wavenet")
            elif "Neural2" in name:
                tags.append("neural2")
            elif "Studio" in name:
                tags.append("studio")
            elif "Standard" in name:
                tags.append("standard")

            result.append(VoiceInfo(
                voice_id=name,
                name=name,
                gender=gender,
                language=language,
                tags=tags,
                engine=self.engine_name,
            ))
        return result

    async def generate(self, text: str, voice_id: str,
                       output_path: str, **options) -> str:
        key = self._get_key()
        if not key:
            raise RuntimeError("Gemini TTS API 키 미설정")

        speed = options.get("speed", 1.0)
        pitch = options.get("pitch", 0.0)
        lang_code = voice_id.rsplit("-", 1)[0] if "-" in voice_id else "ko-KR"

        payload = {
            "input": {"text": text},
            "voice": {
                "languageCode": lang_code,
                "name": voice_id,
            },
            "audioConfig": {
                "audioEncoding": "MP3",
                "speakingRate": speed,
                "pitch": pitch,
            }
        }

        resp = requests.post(
            f"{API_URL}/text:synthesize",
            params={"key": key},
            json=payload,
            timeout=30,
        )
        resp.raise_for_status()
        audio_b64 = resp.json().get("audioContent", "")
        audio_bytes = base64.b64decode(audio_b64)

        with open(output_path, "wb") as f:
            f.write(audio_bytes)
        return output_path

    async def preview(self, text: str, voice_id: str, **options) -> bytes:
        import tempfile, os
        tmp = tempfile.mktemp(suffix=".mp3")
        try:
            await self.generate(text[:100], voice_id, tmp, **options)
            with open(tmp, "rb") as f:
                return f.read()
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
