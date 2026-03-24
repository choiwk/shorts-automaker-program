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

    # 한국어: 남자/여자 대표 음성만 노출 (중복 제거)
    CURATED = {
        "ko": [
            {"voice_id": "ko-KR-InJoonNeural",  "name": "남자 음성 (InJoon)", "gender": "male"},
            {"voice_id": "ko-KR-SunHiNeural",   "name": "여자 음성 (SunHi)",  "gender": "female"},
        ],
        "en": [
            {"voice_id": "en-US-GuyNeural",    "name": "Male (Guy)",    "gender": "male"},
            {"voice_id": "en-US-JennyNeural",  "name": "Female (Jenny)", "gender": "female"},
        ],
        "ja": [
            {"voice_id": "ja-JP-KeitaNeural",  "name": "男性 (Keita)",  "gender": "male"},
            {"voice_id": "ja-JP-NanamiNeural", "name": "女性 (Nanami)", "gender": "female"},
        ],
    }

    async def list_voices(self, language: str = "ko") -> List[VoiceInfo]:
        curated = self.CURATED.get(language, self.CURATED.get("en", []))
        return [
            VoiceInfo(
                voice_id=v["voice_id"],
                name=v["name"],
                gender=v["gender"],
                language=language,
                tags=["neural", v["gender"]],
                engine=self.engine_name,
            )
            for v in curated
        ]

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
