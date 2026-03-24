"""
앱 설정 — 환경변수, API 키, 경로
"""
import os, json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent  # shorts-auto-pipe/

def _load_env(path: str = None) -> dict:
    if path is None:
        path = str(BASE_DIR / ".env")
    env = {}
    if os.path.exists(path):
        for line in open(path):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    return env

_env = _load_env()

# API Keys
YOUTUBE_API_KEY: str = os.environ.get("YOUTUBE_API_KEY") or _env.get("YOUTUBE_API_KEY", "")
OPENAI_API_KEY:  str = os.environ.get("OPENAI_API_KEY")  or _env.get("OPENAI_API_KEY", "")
ELEVENLABS_API_KEY: str = os.environ.get("ELEVENLABS_API_KEY") or _env.get("ELEVENLABS_API_KEY", "")
GEMINI_API_KEY: str = os.environ.get("GEMINI_API_KEY") or _env.get("GEMINI_API_KEY", "")
TYPECAST_API_KEY: str = os.environ.get("TYPECAST_API_KEY") or _env.get("TYPECAST_API_KEY", "")

# Paths
MP3_OUTPUT_DIR    = BASE_DIR / "output" / "mp3"
VIDEO_OUTPUT_DIR  = BASE_DIR / "output" / "videos"
RESULTS_DIR       = BASE_DIR / "output" / "results"
RENDERED_DIR      = BASE_DIR / "output" / "rendered"
PROGRESS_DIR      = BASE_DIR / "output" / "progress"
PROJECTS_DIR      = BASE_DIR / "app" / "storage" / "projects"
CAPCUT_PACKAGES   = BASE_DIR / "output" / "capcut"

# Ensure dirs
for d in [MP3_OUTPUT_DIR, VIDEO_OUTPUT_DIR, RESULTS_DIR, RENDERED_DIR,
          PROGRESS_DIR, PROJECTS_DIR, CAPCUT_PACKAGES]:
    d.mkdir(parents=True, exist_ok=True)

# YouTube API
YT_VIDEOS_URL   = "https://www.googleapis.com/youtube/v3/videos"
YT_COMMENTS_URL = "https://www.googleapis.com/youtube/v3/commentThreads"
YT_CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"
YT_SEARCH_URL   = "https://www.googleapis.com/youtube/v3/search"

# Golden Channels
_golden_channels: dict = {}
_gc_path = BASE_DIR / "golden_channels.json"
if _gc_path.exists():
    try:
        _golden_channels = json.loads(_gc_path.read_text())
    except Exception:
        pass

def get_golden_channels() -> dict:
    return _golden_channels

# TTS API Keys config (for dynamic management)
TTS_CONFIG_PATH = BASE_DIR / "tts_config.json"

def load_tts_config() -> dict:
    if TTS_CONFIG_PATH.exists():
        try:
            return json.loads(TTS_CONFIG_PATH.read_text())
        except Exception:
            pass
    return {
        "elevenlabs": {"api_key": ELEVENLABS_API_KEY},
        "gemini": {"api_key": GEMINI_API_KEY},
        "typecast": {"api_key": TYPECAST_API_KEY},
    }

def save_tts_config(config: dict):
    TTS_CONFIG_PATH.write_text(json.dumps(config, indent=2))
