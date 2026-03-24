"""
프로젝트 데이터 모델 — 모든 단계의 데이터를 하나로 통합
"""
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime
import uuid


class Sentence(BaseModel):
    id: str = Field(default_factory=lambda: f"s-{uuid.uuid4().hex[:6]}")
    text: str = ""
    start_time: float = 0.0
    end_time: float = 0.0
    tts_audio_file: Optional[str] = None
    locked: bool = False


class Chapter(BaseModel):
    id: str = Field(default_factory=lambda: f"ch-{uuid.uuid4().hex[:4]}")
    title: str = ""
    sentences: List[Sentence] = []


class Script(BaseModel):
    language: str = "ko"
    chapters: List[Chapter] = []
    edit_history: List[Dict[str, Any]] = []


class TTSSettings(BaseModel):
    engine: str = "edge-tts"
    voice_id: str = "ko-KR-SunHiNeural"
    options: Dict[str, Any] = {"speed": 1.0}


class SceneEffect(BaseModel):
    type: str = "none"   # zoom_in, zoom_out, pan, fade, ken_burns
    params: Dict[str, Any] = {}


class Scene(BaseModel):
    id: str = Field(default_factory=lambda: f"sc-{uuid.uuid4().hex[:6]}")
    order: int = 0
    sentence_ids: List[str] = []
    image_url: Optional[str] = None
    video_clip_url: Optional[str] = None
    thumbnail_url: Optional[str] = None
    duration: float = 3.0
    duration_mode: str = "manual"   # manual, fit_to_audio
    effects: SceneEffect = SceneEffect()
    transition: str = "cut"  # cut, fade, dissolve


class SubtitleStyle(BaseModel):
    font_family: str = "Noto Sans KR"
    font_size: int = 48
    font_weight: int = 700
    color: str = "#FFFFFF"
    outline_enabled: bool = True
    outline_color: str = "#000000"
    outline_width: int = 2
    background_enabled: bool = True
    background_color: str = "rgba(0,0,0,0.5)"
    background_padding: int = 8
    position: str = "bottom"   # top, center, bottom
    position_y: int = 80       # % from bottom


class SubtitleSettings(BaseModel):
    global_style: SubtitleStyle = SubtitleStyle()
    per_subtitle_overrides: Dict[str, Dict[str, Any]] = {}


class RenderSettings(BaseModel):
    width: int = 1080
    height: int = 1920
    fps: int = 30
    format: str = "mp4"


class SourceInfo(BaseModel):
    url: str = ""
    video_id: str = ""
    title: str = ""
    channel: str = ""
    copyright_status: str = ""
    analysis: Dict[str, Any] = {}


class Project(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    version: str = "2.0"
    name: str = "새 프로젝트"
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now().isoformat())
    source: SourceInfo = SourceInfo()
    script: Script = Script()
    tts: TTSSettings = TTSSettings()
    scenes: List[Scene] = []
    subtitles: SubtitleSettings = SubtitleSettings()
    render_settings: RenderSettings = RenderSettings()
    export: Dict[str, Any] = {}

    def touch(self):
        self.updated_at = datetime.now().isoformat()
