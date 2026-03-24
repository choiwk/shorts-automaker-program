"""
Typecast TTS Provider — 한국어 특화 AI 음성
API 문서: https://developers.typecast.ai/
참고: Typecast는 REST API 기반이며 감정/템포/피치 파라미터 지원
"""
import requests, time
from typing import List
from . import TTSProvider, VoiceInfo
from ...config import load_tts_config


API_BASE = "https://typecast.ai/api"


class TypecastProvider(TTSProvider):
    engine_name = "typecast"
    supports_speed = True
    supports_pitch = True
    supports_emotion = True
    requires_api_key = True

    def _get_key(self) -> str:
        cfg = load_tts_config()
        return cfg.get("typecast", {}).get("api_key", "")

    def is_configured(self) -> bool:
        return bool(self._get_key())

    def get_options_schema(self) -> dict:
        return {
            "speed": {"type": "range", "min": 0.5, "max": 2.0, "default": 1.0, "step": 0.1,
                      "label": "속도"},
            "pitch": {"type": "range", "min": -12, "max": 12, "default": 0, "step": 1,
                      "label": "피치"},
            "emotion": {"type": "select",
                        "choices": ["neutral", "happy", "sad", "angry", "surprise", "disgust"],
                        "default": "neutral", "label": "감정"},
            "emotion_strength": {"type": "range", "min": 0, "max": 2, "default": 1, "step": 0.1,
                                  "label": "감정 강도"},
        }

    async def list_voices(self, language: str = "ko") -> List[VoiceInfo]:
        key = self._get_key()
        if not key:
            return []

        try:
            resp = requests.get(
                f"{API_BASE}/actors",
                headers={"Authorization": f"Bearer {key}"},
                params={"lang": language},
                timeout=10,
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            print(f"[Typecast] voice list 실패: {e}")
            return []

        result = []
        for actor in data.get("result", data.get("actors", [])):
            actor_id = actor.get("actor_id", actor.get("id", ""))
            name = actor.get("name", {})
            if isinstance(name, dict):
                name = name.get("ko", name.get("en", str(actor_id)))

            gender = actor.get("gender", "unknown")
            age = actor.get("age", "unknown")
            tags = [t for t in [gender, age] if t and t != "unknown"]
            styles = actor.get("styles", [])
            if styles:
                tags.extend(styles[:3])

            result.append(VoiceInfo(
                voice_id=str(actor_id),
                name=str(name),
                gender=gender,
                age=age,
                language=language,
                tags=tags,
                preview_url=actor.get("sample_audio_url"),
                engine=self.engine_name,
            ))
        return result

    async def generate(self, text: str, voice_id: str,
                       output_path: str, **options) -> str:
        key = self._get_key()
        if not key:
            raise RuntimeError("Typecast API 키 미설정")

        speed = options.get("speed", 1.0)
        pitch = options.get("pitch", 0)
        emotion = options.get("emotion", "neutral")
        emotion_strength = options.get("emotion_strength", 1.0)

        # 1. TTS 요청 생성
        payload = {
            "actor_id": voice_id,
            "text": text,
            "lang": "ko",
            "tempo": speed,
            "pitch": pitch,
            "emotion": emotion,
            "emotion_strength": emotion_strength,
        }

        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

        resp = requests.post(
            f"{API_BASE}/speak",
            headers=headers,
            json=payload,
            timeout=30,
        )
        resp.raise_for_status()
        result = resp.json()

        # 2. 비동기 결과 대기 (Typecast는 비동기 생성)
        speak_url = result.get("result", {}).get("speak_v2_url") or result.get("speak_url", "")
        if speak_url:
            for _ in range(30):  # 최대 30초 대기
                time.sleep(1)
                status_resp = requests.get(speak_url, headers=headers, timeout=10)
                status_data = status_resp.json()
                audio_url = status_data.get("result", {}).get("audio_download_url")
                if audio_url:
                    audio_resp = requests.get(audio_url, timeout=30)
                    with open(output_path, "wb") as f:
                        f.write(audio_resp.content)
                    return output_path
            raise RuntimeError("Typecast TTS 생성 타임아웃")

        # Direct response 방식
        if "audio" in result:
            import base64
            audio_bytes = base64.b64decode(result["audio"])
            with open(output_path, "wb") as f:
                f.write(audio_bytes)
            return output_path

        raise RuntimeError(f"Typecast 응답 형식 불명: {list(result.keys())}")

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
