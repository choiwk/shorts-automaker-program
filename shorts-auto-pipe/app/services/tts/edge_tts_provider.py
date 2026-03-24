"""
Edge-TTS Provider — 기존 TTS 엔진 (무료, API 키 불요)
"""
from typing import List
from . import TTSProvider, VoiceInfo


VOICES = {
    "ko": {"female": "ko-KR-SunHiNeural",  "male": "ko-KR-InJoonNeural"},
    "en": {"female": "en-US-JennyNeural",   "male": "en-US-GuyNeural"},
    "ja": {"female": "ja-JP-NanamiNeural",  "male": "ja-JP-KeitaNeural"},
}


class EdgeTTSProvider(TTSProvider):
    engine_name = "edge-tts"
    supports_speed = True
    supports_pitch = True
    supports_emotion = False
    requires_api_key = False

    async def list_voices(self, language: str = "ko") -> List[VoiceInfo]:
        try:
            import edge_tts
            voices = await edge_tts.list_voices()
        except ImportError:
            return self._fallback_voices(language)

        result = []
        lang_prefix = language.lower()
        for v in voices:
            locale = v.get("Locale", "").lower()
            if not locale.startswith(lang_prefix):
                continue
            gender = "female" if "Female" in v.get("Gender", "") else "male"
            tags = []
            if "Neural" in v.get("ShortName", ""):
                tags.append("neural")
            tags.append(gender)
            result.append(VoiceInfo(
                voice_id=v["ShortName"],
                name=v.get("FriendlyName", v["ShortName"]),
                gender=gender,
                language=locale[:2],
                tags=tags,
                engine=self.engine_name,
            ))
        return result

    async def generate(self, text: str, voice_id: str,
                       output_path: str, **options) -> str:
        import edge_tts
        rate = options.get("rate", "+25%")
        pitch = options.get("pitch", "+0Hz")
        if isinstance(pitch, (int, float)):
            pitch = f"{pitch:+d}Hz"
        comm = edge_tts.Communicate(text, voice_id, rate=rate, pitch=pitch)
        await comm.save(output_path)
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

    def _fallback_voices(self, language: str) -> List[VoiceInfo]:
        lang_voices = VOICES.get(language, VOICES["en"])
        result = []
        for gender, vid in lang_voices.items():
            result.append(VoiceInfo(
                voice_id=vid, name=vid, gender=gender,
                language=language, tags=["neural", gender],
                engine=self.engine_name,
            ))
        return result
