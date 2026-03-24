"""Request/Response models"""
from pydantic import BaseModel, Field
from typing import Optional, List


class AnalyzeRequest(BaseModel):
    youtube_url:    str
    fetch_comments: bool = True
    max_comments:   int  = Field(20, ge=1, le=100)

class TTSRequest(BaseModel):
    video_id: str
    script:   str
    lang:     str = "ko"
    gender:   str = "female"
    rate:     str = "+25%"
    engine:   str = "edge-tts"    # edge-tts | elevenlabs | gemini | typecast
    voice_id: Optional[str] = None  # engine-specific voice id

class ScriptRequest(BaseModel):
    video_id:           str
    title:              str
    description:        str = ""
    channel_title:      str = ""
    comment_summary:    str = ""
    transcription_text: str = ""
    openai_api_key:     str = ""

class ScriptSaveRequest(BaseModel):
    job_id:   str
    video_id: str
    script:   str

class RenderRequest(BaseModel):
    job_id:        str
    video_id:      str
    subtitle_blur: bool = False
    remove_text:   bool = False
