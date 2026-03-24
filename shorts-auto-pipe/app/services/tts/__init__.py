"""
TTS Provider Adapter Pattern
각 엔진은 TTSProvider 인터페이스를 구현
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class VoiceInfo:
    voice_id: str
    name: str
    gender: str = "unknown"      # male, female, unknown
    age: str = "unknown"         # young, middle, old, unknown
    language: str = "ko"
    tags: List[str] = field(default_factory=list)  # 나레이션, 밝음, 차분, etc.
    preview_url: Optional[str] = None
    engine: str = ""

    def to_dict(self):
        return {
            "voice_id": self.voice_id,
            "name": self.name,
            "gender": self.gender,
            "age": self.age,
            "language": self.language,
            "tags": self.tags,
            "preview_url": self.preview_url,
            "engine": self.engine,
        }


class TTSProvider(ABC):
    """TTS 엔진 공통 인터페이스"""

    engine_name: str = ""
    supports_speed: bool = True
    supports_pitch: bool = False
    supports_emotion: bool = False
    requires_api_key: bool = False

    @abstractmethod
    async def list_voices(self, language: str = "ko") -> List[VoiceInfo]:
        """사용 가능한 음성 목록 반환"""
        ...

    @abstractmethod
    async def generate(self, text: str, voice_id: str,
                       output_path: str, **options) -> str:
        """TTS 생성 → 파일 경로 반환"""
        ...

    @abstractmethod
    async def preview(self, text: str, voice_id: str, **options) -> bytes:
        """짧은 미리듣기 오디오 바이트 반환"""
        ...

    def is_configured(self) -> bool:
        """API 키 설정 여부"""
        return True

    def get_options_schema(self) -> dict:
        """엔진별 지원 옵션 스키마"""
        opts = {}
        if self.supports_speed:
            opts["speed"] = {"type": "range", "min": 0.5, "max": 2.0, "default": 1.0, "step": 0.05}
        if self.supports_pitch:
            opts["pitch"] = {"type": "range", "min": -10, "max": 10, "default": 0, "step": 1}
        if self.supports_emotion:
            opts["emotion"] = {"type": "select", "choices": ["neutral", "happy", "sad", "angry", "surprise"]}
        return opts
