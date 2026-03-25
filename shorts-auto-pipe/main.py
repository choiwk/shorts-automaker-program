"""
main.py — YouTube Shorts Studio v8.0.0

변경 사항:
  ① /script/save     — 대본 저장 (결과 JSON 업데이트)
  ② 댓글 비활성화 이유 응답에 포함
  ③ /history         — 이전 분석 결과 목록 조회
  ④ 황금채널 리스트   — golden_channels.json 기반 자동 SAFE 판정
  ⑤ TTS 기본 1.25배속 — rate=+25%
  ⑥ /golden-channels — 황금채널 리스트 조회 API
  ⑦ FFmpeg 기반 렌더링 (Remotion 제거) — 자막 블러 + 제목 오버레이 + TTS 믹싱
  ⑧ CapCut용 소재 패키지 자동 생성 — /render/capcut-package
"""

from fastapi import FastAPI, Query, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from typing import Optional, List
from pathlib import Path
from dataclasses import dataclass, field as dc_field
from datetime import date, datetime
import asyncio, uuid, json, re, os, sys, subprocess, requests, time, traceback, shutil, tempfile, zipfile
from PIL import Image, ImageDraw, ImageFont


# ═══════════════════════════════════════════════════════════════
# CONFIG
# ═══════════════════════════════════════════════════════════════
def _load_env(path: str = ".env") -> dict:
    env = {}
    if os.path.exists(path):
        for line in open(path):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    return env

_env = _load_env()
YOUTUBE_API_KEY: str = os.environ.get("YOUTUBE_API_KEY") or _env.get("YOUTUBE_API_KEY", "")
OPENAI_API_KEY:  str = os.environ.get("OPENAI_API_KEY")  or _env.get("OPENAI_API_KEY", "")
MP3_OUTPUT_DIR       = Path("output/mp3")
VIDEO_OUTPUT_DIR     = Path("output/videos")


# ═══════════════════════════════════════════════════════════════
# MODELS
# ═══════════════════════════════════════════════════════════════
class AnalyzeRequest(BaseModel):
    youtube_url:    str
    fetch_comments: bool = True
    max_comments:   int  = Field(20, ge=1, le=100)

class TTSRequest(BaseModel):
    video_id: str
    script:   str
    lang:     str = "ko"
    gender:   str = "female"
    rate:     str = "+25%"     # 기본 1.25배속
    engine:   str = "edge-tts"   # edge-tts | elevenlabs | gemini | typecast
    voice_id: str = ""           # 엔진별 음성 ID

class ScriptRequest(BaseModel):
    video_id:           str
    title:              str
    description:        str = ""
    channel_title:      str = ""
    comment_summary:    str = ""
    transcription_text: str = ""
    openai_api_key:     str = ""

class ScriptSaveRequest(BaseModel):
    """① 대본 저장 — 결과 JSON에 반영"""
    job_id:   str
    video_id: str
    script:   str


# ═══════════════════════════════════════════════════════════════
# MODULE 1: YouTube URL 파싱
# ═══════════════════════════════════════════════════════════════
def extract_video_id(url: str) -> str:
    patterns = [
        r"youtube\.com/watch\?v=([a-zA-Z0-9_\-]{11})",
        r"youtu\.be/([a-zA-Z0-9_\-]{11})",
        r"youtube\.com/shorts/([a-zA-Z0-9_\-]{11})",
        r"youtube\.com/embed/([a-zA-Z0-9_\-]{11})",
    ]
    for p in patterns:
        m = re.search(p, url)
        if m:
            return m.group(1)
    raise ValueError(f"유효한 YouTube URL이 아닙니다: {url}")


# ═══════════════════════════════════════════════════════════════
# MODULE 2: YouTube API — 영상 상세 정보
# ═══════════════════════════════════════════════════════════════
YT_VIDEOS_URL    = "https://www.googleapis.com/youtube/v3/videos"
YT_COMMENTS_URL  = "https://www.googleapis.com/youtube/v3/commentThreads"
YT_CHANNELS_URL  = "https://www.googleapis.com/youtube/v3/channels"

def fetch_video_info(video_id: str) -> dict:
    params = {
        "part": "snippet,statistics,status,contentDetails",
        "id":   video_id,
        "key":  YOUTUBE_API_KEY,
    }
    resp = requests.get(YT_VIDEOS_URL, params=params, timeout=10)
    resp.raise_for_status()
    items = resp.json().get("items", [])
    if not items:
        raise ValueError(f"영상을 찾을 수 없습니다: {video_id}")

    item    = items[0]
    snippet = item["snippet"]
    stats   = item.get("statistics", {})
    status  = item.get("status", {})
    details = item.get("contentDetails", {})

    return {
        "video_id":      video_id,
        "title":         snippet.get("title", ""),
        "description":   snippet.get("description", ""),
        "channel_title": snippet.get("channelTitle", ""),
        "channel_id":    snippet.get("channelId", ""),
        "published_at":  snippet.get("publishedAt", ""),
        "thumbnail_url": snippet.get("thumbnails", {}).get("high", {}).get("url", ""),
        "video_url":     f"https://www.youtube.com/watch?v={video_id}",
        "tags":          snippet.get("tags", []),
        "category_id":   snippet.get("categoryId", ""),
        "license":       status.get("license", "youtube"),
        "duration":      details.get("duration", ""),
        "stats": {
            "view_count":    stats.get("viewCount", "0"),
            "like_count":    stats.get("likeCount", "0"),
            "comment_count": stats.get("commentCount", "0"),
        },
    }


def fetch_channel_handle(channel_id: str) -> str:
    """채널 ID → @handle 조회 (황금채널 매칭용)"""
    try:
        params = {"part": "snippet", "id": channel_id, "key": YOUTUBE_API_KEY}
        resp = requests.get(YT_CHANNELS_URL, params=params, timeout=10)
        resp.raise_for_status()
        items = resp.json().get("items", [])
        if items:
            custom_url = items[0]["snippet"].get("customUrl", "")
            # customUrl returns "@handle" format
            return custom_url.lstrip("@") if custom_url else ""
    except Exception:
        pass
    return ""


def fetch_comments(video_id: str, max_results: int = 20) -> dict:
    """
    ② 댓글 수집 — 비활성화 이유 포함
    Returns:
        {
          "comments": [...],
          "status": "ok" | "disabled" | "error",
          "reason": 설명 문자열
        }
    """
    try:
        params = {
            "part":       "snippet",
            "videoId":    video_id,
            "maxResults": min(max_results, 100),
            "order":      "relevance",
            "key":        YOUTUBE_API_KEY,
        }
        resp = requests.get(YT_COMMENTS_URL, params=params, timeout=10)

        # 403 — 댓글 비활성화 또는 권한 없음
        if resp.status_code == 403:
            err_reason = ""
            try:
                err_reason = resp.json()["error"]["errors"][0].get("reason", "")
            except Exception:
                pass

            if err_reason == "commentsDisabled":
                return {"comments": [], "status": "disabled",
                        "reason": "채널 또는 영상에서 댓글을 비활성화했습니다."}
            return {"comments": [], "status": "disabled",
                    "reason": "댓글에 접근할 수 없습니다 (권한 없음)."}

        resp.raise_for_status()

        comments = []
        for item in resp.json().get("items", []):
            top = item["snippet"]["topLevelComment"]["snippet"]
            comments.append({
                "author":    top.get("authorDisplayName", ""),
                "text":      top.get("textOriginal", ""),
                "likes":     top.get("likeCount", 0),
                "published": top.get("publishedAt", ""),
            })

        return {
            "comments": comments,
            "status":   "ok",
            "reason":   f"{len(comments)}개 댓글 수집 완료",
        }

    except Exception as e:
        return {"comments": [], "status": "error", "reason": str(e)}


# ═══════════════════════════════════════════════════════════════
# MODULE 3: Copyright Checker
# ═══════════════════════════════════════════════════════════════
# ── 권리관리사 탐지 키워드 ─────────────────────────────────────
RIGHTS_KEYWORDS = [
    "jukin", "jukinmedia", "viralhog", "storyful", "newsflare",
    "bviral", "caters", "jam press", "media drum",
    "licensed by", "rights managed", "all rights reserved",
    "contact for licensing",
]

# ── 리업로드 / 편집 채널 탐지 키워드 ──────────────────────────
REUPLOAD_CHANNEL_KEYWORDS = [
    "compilation", "컴필레이션", "best of", "top 10", "top10",
    "funny moments", "fails", "highlights", "편집", "모음",
    "clip", "clips", "재업", "reupload", "re-upload",
    "daily", "weekly", "best clips", "funniest",
]
REUPLOAD_DESC_KEYWORDS = [
    "credit", "credits", "original video", "original creator",
    "출처", "원본", "원작자", "영상 출처", "video by", "filmed by",
    "courtesy of", "submitted by", "sent by", "uploaded by",
    "follow the original", "원본 채널", "all credit",
    "i do not own", "i don't own", "no copyright intended",
    "copyright belongs", "belongs to", "저작권은",
]

SAFE_PAT    = [r"cc[\s\-]?by(?![\s\-]nc)", r"\bcc0\b", r"creative commons zero"]
CAUTION_PAT = [r"cc[\s\-]?by[\s\-]?nc"]


@dataclass
class CopyrightResult:
    verdict:           str
    reason:            str
    risk_signals:      list = dc_field(default_factory=list)
    action:            str  = ""
    log_line:          str  = ""
    is_reupload:       bool = False   # 리업로드 여부
    reupload_signals:  list = dc_field(default_factory=list)
    original_hints:    list = dc_field(default_factory=list)   # 원작자 힌트


def _detect_reupload(channel_title: str, description: str, tags: list) -> tuple[bool, list, list]:
    """
    리업로드 / 편집 채널 탐지
    Returns: (is_reupload, signals, original_hints)
    """
    signals        = []
    original_hints = []
    ch_lower       = channel_title.lower()
    desc_lower     = description.lower()
    tags_lower     = " ".join(t.lower() for t in (tags or []))

    # 1. 채널명에 컴필레이션 키워드
    for kw in REUPLOAD_CHANNEL_KEYWORDS:
        if kw in ch_lower:
            signals.append(f"채널명에 편집/컴필레이션 키워드: '{kw}'")
            break

    # 2. 설명란에 출처 표기 키워드
    for kw in REUPLOAD_DESC_KEYWORDS:
        if kw in desc_lower:
            signals.append(f"설명란에 출처 표기: '{kw}'")
            break

    # 3. 설명란에서 원작자 힌트 추출
    # "Credit: @username" / "Original: ..." / "출처: ..." 패턴
    credit_patterns = [
        r"credit[s]?\s*[:\-–]\s*(.{3,60})",
        r"original\s*(video|creator|channel)?\s*[:\-–]\s*(.{3,60})",
        r"출처\s*[:\-–]\s*(.{3,80})",
        r"원본\s*(채널|영상)?\s*[:\-–]\s*(.{3,80})",
        r"filmed\s*by\s*[:\-–]?\s*(.{3,60})",
        r"video\s*by\s*[:\-–]?\s*(.{3,60})",
        r"courtesy\s*of\s*[:\-–]?\s*(.{3,60})",
        r"@([a-zA-Z0-9_\.]{3,40})",   # @username 멘션
    ]
    for pat in credit_patterns:
        matches = re.findall(pat, desc_lower, re.IGNORECASE)
        for m in matches:
            hint = m.strip()[:60] if isinstance(m, str) else m[-1].strip()[:60]
            if hint and hint not in original_hints:
                original_hints.append(hint)

    is_reupload = len(signals) > 0
    return is_reupload, signals, original_hints


YT_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"


def find_original_creator(video_id: str, title: str, channel_id: str,
                           published_at: str) -> dict:
    """
    원작자 추정 — YouTube 검색으로 유사 영상을 찾아 가장 먼저 업로드한 채널 식별

    Returns:
        {
            "has_earlier": bool,          # 더 일찍 올라온 영상이 있는지
            "candidates": [               # 후보 리스트 (최대 5개, 업로드 순)
                {"title": ..., "channel": ..., "channel_id": ...,
                 "video_id": ..., "published_at": ..., "url": ...}
            ],
            "likely_original": {...} | None,   # 가장 유력한 원작자
            "confidence": "high" | "medium" | "low",
            "reason": str,
        }
    """
    if not YOUTUBE_API_KEY:
        return {"has_earlier": False, "candidates": [], "likely_original": None,
                "confidence": "low", "reason": "API 키 없음"}

    # 제목에서 검색 키워드 추출 (해시태그, 특수문자 제거)
    keywords = re.sub(r'#\S+', '', title)              # 해시태그 제거
    keywords = re.sub(r'[^\w\s]', ' ', keywords)       # 특수문자 제거
    keywords = ' '.join(keywords.split()[:6])           # 최대 6단어

    if len(keywords.strip()) < 3:
        return {"has_earlier": False, "candidates": [], "likely_original": None,
                "confidence": "low", "reason": "검색 키워드가 너무 짧음"}

    try:
        # YouTube Search API — 관련 영상 검색 (업로드 날짜순)
        params = {
            "part": "snippet",
            "q": keywords,
            "type": "video",
            "order": "date",           # 날짜순
            "maxResults": 15,
            "key": YOUTUBE_API_KEY,
        }
        resp = requests.get(YT_SEARCH_URL, params=params, timeout=10)
        resp.raise_for_status()
        items = resp.json().get("items", [])

        # 자기 자신 제외 + 채널 정보 수집
        candidates = []
        for item in items:
            snip = item["snippet"]
            vid  = item["id"].get("videoId", "")
            if vid == video_id:
                continue
            candidates.append({
                "title":        snip.get("title", ""),
                "channel":      snip.get("channelTitle", ""),
                "channel_id":   snip.get("channelId", ""),
                "video_id":     vid,
                "published_at": snip.get("publishedAt", ""),
                "url":          f"https://www.youtube.com/watch?v={vid}",
            })

        # 업로드 날짜 기준 정렬 (오래된 순)
        candidates.sort(key=lambda c: c["published_at"])

        # 현재 영상보다 먼저 업로드된 것 필터링
        earlier = [c for c in candidates if c["published_at"] < published_at]

        if not earlier:
            return {
                "has_earlier": False, "candidates": candidates[:5],
                "likely_original": None,
                "confidence": "medium",
                "reason": "이 채널이 첫 업로더일 가능성이 높음 (유사 영상 중 가장 먼저 업로드)",
            }

        likely = earlier[0]  # 가장 먼저 올린 영상
        # 같은 채널이면 스킵
        if likely["channel_id"] == channel_id:
            remaining = [c for c in earlier if c["channel_id"] != channel_id]
            if not remaining:
                return {
                    "has_earlier": False, "candidates": candidates[:5],
                    "likely_original": None,
                    "confidence": "medium",
                    "reason": "같은 채널의 이전 업로드만 발견 — 원작자일 가능성 높음",
                }
            likely = remaining[0]

        confidence = "high" if len(earlier) >= 3 else "medium"

        return {
            "has_earlier": True,
            "candidates": earlier[:5],
            "likely_original": likely,
            "confidence": confidence,
            "reason": f"'{likely['channel']}' 채널이 {likely['published_at'][:10]}에 먼저 업로드 — 원작자 추정",
        }

    except Exception as e:
        return {"has_earlier": False, "candidates": [], "likely_original": None,
                "confidence": "low", "reason": f"검색 실패: {str(e)}"}


def _load_golden_channels() -> dict:
    """황금채널 리스트 로드"""
    gc_path = Path(__file__).parent / "golden_channels.json"
    if gc_path.exists():
        return json.loads(gc_path.read_text())
    return {"handles": [], "channel_ids": []}

_golden_channels = _load_golden_channels()


def is_golden_channel(channel_id: str = "", handle: str = "") -> bool:
    """채널이 황금채널 리스트에 포함되는지 확인"""
    if channel_id and channel_id in _golden_channels.get("channel_ids", []):
        return True
    if handle and handle.lower() in _golden_channels.get("handles", []):
        return True
    return False


def check_copyright(
    video_id:      str,
    channel_title: str,
    description:   str,
    license_field: str  = "youtube",
    tags:          list = None,
    channel_id:    str  = "",
) -> CopyrightResult:
    """
    5단계 저작권 판별 (+ 황금채널 자동 SAFE)
      0. 황금채널 리스트 체크
      1. 권리관리사 키워드 탐지
      2. 리업로드 / 편집 채널 탐지
      3. 라이선스 확인
      4. 설명란 비어있는지 확인
      5. 최종 판정
    """
    # ── 0단계: 황금채널 체크 ──────────────────────────────────
    _is_golden = is_golden_channel(channel_id=channel_id)
    if not _is_golden and channel_id:
        # channel_id로 매칭 안되면 handle 조회 후 매칭
        ch_handle = fetch_channel_handle(channel_id)
        if ch_handle:
            _is_golden = is_golden_channel(handle=ch_handle)

    if _is_golden:
        log = (f"{video_id} / YouTube / {channel_title} / "
               f"SAFE / {date.today()} / 황금채널 리스트 확인됨")
        return CopyrightResult(
            verdict="SAFE", reason="황금채널 리스트에 포함된 채널 — 사용 가능",
            risk_signals=["황금채널 리스트 확인됨"], action="사용 가능 — 출처 명시 후 진행",
            log_line=log, is_reupload=False,
        )

    verdict        = "SAFE"
    signals        = []
    combined       = f"{channel_title} {description}".lower()
    desc_lower     = description.lower()

    # ── 1단계: 권리관리사 키워드 ──────────────────────────────
    found = [kw for kw in RIGHTS_KEYWORDS if kw in combined]
    if found:
        signals.extend([f"권리관리사 키워드 탐지: '{kw}'" for kw in found])
        verdict = "REJECT" if "all rights reserved" in combined else "RISKY"

    # ── 2단계: 리업로드 / 편집 채널 탐지 ─────────────────────
    is_reupload, reupload_signals, original_hints = _detect_reupload(
        channel_title, description, tags or []
    )
    if is_reupload:
        signals.extend(reupload_signals)
        # 권리관리사 미탐지 상태에서 리업로드 감지 → RISKY 상향
        if verdict == "SAFE":
            verdict = "RISKY"
        elif verdict == "CAUTION":
            verdict = "RISKY"

    # ── 3단계: 라이선스 확인 ──────────────────────────────────
    if license_field == "creativeCommon" or any(re.search(p, desc_lower) for p in SAFE_PAT):
        # CC 라이선스 명시 → 리업로드 아닌 경우만 SAFE
        if verdict == "SAFE" and not is_reupload:
            verdict = "SAFE"
    elif any(re.search(p, desc_lower) for p in CAUTION_PAT):
        signals.append("CC BY-NC 라이선스: 비상업 용도만 허용")
        if verdict == "SAFE":
            verdict = "CAUTION"
    else:
        if verdict == "SAFE":
            verdict = "CAUTION"

    # ── 4단계: 설명란 없음 ────────────────────────────────────
    if len(description.strip()) < 20:
        signals.append("설명란 없음 → 출처 추적 불가")

    # ── 판정 메시지 ───────────────────────────────────────────
    action_map = {
        "SAFE":    "사용 가능 — 출처 명시 후 진행",
        "CAUTION": "원본 채널에 직접 확인 요청 권장",
        "RISKY":   "리업로드/편집 영상 의심 — 원작자 확인 필수",
        "REJECT":  "사용 금지 — 권리관리사 또는 All Rights Reserved 확인됨",
    }
    reason_map = {
        "SAFE":    "명확한 라이선스 확인, 상업 사용 가능",
        "CAUTION": "원본 추정되나 권리 확인 부족",
        "RISKY":   "리업로드 또는 편집 채널로 추정 — 원작자가 따로 존재할 가능성 높음",
        "REJECT":  "권리관리사 확인됨 또는 All Rights Reserved 명시",
    }

    log = (f"{video_id} / YouTube / {channel_title} / "
           f"{verdict} / {date.today()} / {', '.join(signals) or '없음'}")

    return CopyrightResult(
        verdict          = verdict,
        reason           = reason_map[verdict],
        risk_signals     = signals,
        action           = action_map[verdict],
        log_line         = log,
        is_reupload      = is_reupload,
        reupload_signals = reupload_signals,
        original_hints   = original_hints,
    )


# ═══════════════════════════════════════════════════════════════
# MODULE 4: 콘텐츠 분석
# ═══════════════════════════════════════════════════════════════
def analyze_content(video_info: dict, comments: list, transcription: dict = None) -> dict:
    top_comments  = sorted(comments, key=lambda c: c.get("likes", 0), reverse=True)[:10]
    comment_texts = [c["text"] for c in top_comments if c.get("text")]
    tags          = video_info.get("tags", [])[:10]
    stats         = video_info.get("stats", {})

    def fmt(n):
        n = int(n or 0)
        if n >= 1_000_000: return f"{n/1_000_000:.1f}M"
        if n >= 1_000:     return f"{n/1_000:.1f}K"
        return str(n)

    return {
        "video_id":       video_info["video_id"],
        "title":          video_info["title"],
        "channel_title":  video_info["channel_title"],
        "description":    video_info["description"][:500],
        "thumbnail_url":  video_info["thumbnail_url"],
        "video_url":      video_info["video_url"],
        "published_at":   video_info["published_at"],
        "duration":       video_info.get("duration", ""),
        "tags":           tags,
        "stats": {
            "view_count":    fmt(stats.get("view_count", 0)),
            "like_count":    fmt(stats.get("like_count", 0)),
            "comment_count": fmt(stats.get("comment_count", 0)),
        },
        "top_comments":    top_comments[:5],
        "comment_summary": "\n".join(f"- {t}" for t in comment_texts[:8]) if comment_texts else "(댓글 없음)",
        "gpt_prompt":      _build_gpt_prompt(video_info, comment_texts, tags, transcription),
    }

def _build_gpt_prompt(video_info: dict, comment_texts: list, tags: list,
                       transcription: dict = None) -> str:
    comments_str = "\n".join(f"  • {c}" for c in comment_texts[:5]) if comment_texts else "  (없음)"

    # 음성 분석 결과
    trans_text = ""
    if transcription and transcription.get("status") == "ok" and transcription.get("text"):
        trans_text = transcription["text"][:500]

    trans_section = f"""
[음성 분석 결과]
{trans_text}
""" if trans_text else ""

    return f"""이 영상 한국 쇼츠용 대본으로 만들어줘
{trans_section}
[인기 댓글]
{comments_str}

나레이션 대본만 출력해줘 (설명 없이)."""


# ═══════════════════════════════════════════════════════════════
# MODULE 5: TTS Converter
# ═══════════════════════════════════════════════════════════════
VOICES = {
    "ko": {"female": "ko-KR-SunHiNeural",  "male": "ko-KR-InJoonNeural"},
    "en": {"female": "en-US-JennyNeural",   "male": "en-US-GuyNeural"},
    "ja": {"female": "ja-JP-NanamiNeural",  "male": "ja-JP-KeitaNeural"},
}

def _safe_filename(text: str, max_len: int = 40) -> str:
    return re.sub(r'[\\/*?:"<>|]', "", text).replace(" ", "_")[:max_len]

async def _tts_async(text: str, path: str, voice: str, rate: str = "+0%") -> None:
    try:
        import edge_tts
        await edge_tts.Communicate(text, voice, rate=rate).save(path)
    except ImportError:
        raise RuntimeError("edge-tts 미설치 → pip install edge-tts")

async def convert_to_mp3(text: str, filename: str, lang: str = "ko",
                          gender: str = "female", rate: str = "+25%",
                          output_dir: Path = MP3_OUTPUT_DIR) -> str:
    output_dir.mkdir(parents=True, exist_ok=True)
    voice = VOICES.get(lang, VOICES["en"]).get(gender, VOICES["en"]["female"])
    path  = str(output_dir / f"{_safe_filename(filename)}.mp3")
    await _tts_async(text, path, voice, rate=rate)
    return path


# ═══════════════════════════════════════════════════════════════
# MODULE 6: Video Downloader
# ═══════════════════════════════════════════════════════════════
@dataclass
class DownloadResult:
    video_id:  str
    status:    str
    file_path: str = ""
    file_size: int = 0
    error:     str = ""

def _check_ytdlp() -> bool:
    try:
        subprocess.run(["yt-dlp", "--version"], capture_output=True, check=True)
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False

def _check_ffmpeg() -> bool:
    try:
        subprocess.run(["ffmpeg", "-version"], capture_output=True, check=True)
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False

def apply_subtitle_blur(input_path: str, blur_ratio: float = 0.15,
                         timeout: int = 180) -> str:
    """영상 하단 blur_ratio(기본 15%)를 블러 처리하여 하드코딩 자막 제거"""
    input_p = Path(input_path)
    output_path = input_p.parent / f"{input_p.stem}_blurred.mp4"

    if output_path.exists() and output_path.stat().st_size > 10_000:
        print(f"[BLUR] 이미 존재: {output_path}")
        return str(output_path)

    if not _check_ffmpeg():
        print("[BLUR] ffmpeg 미설치 — 블러 건너뜀")
        return input_path

    filter_complex = (
        f"[0:v]split[orig][blur_src];"
        f"[blur_src]crop=iw:ih*{blur_ratio}:0:ih*(1-{blur_ratio}),"
        f"boxblur=20:5[blurred];"
        f"[orig][blurred]overlay=0:H*(1-{blur_ratio})"
    )
    cmd = [
        "ffmpeg", "-y", "-i", input_path,
        "-filter_complex", filter_complex,
        "-c:a", "copy", "-movflags", "+faststart",
        str(output_path),
    ]
    try:
        print(f"[BLUR] 자막 블러 처리 중: {input_path}")
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if result.returncode != 0:
            print(f"[BLUR] 실패: {result.stderr[-300:]}")
            return input_path
        print(f"[BLUR] 완료: {output_path}")
        return str(output_path)
    except subprocess.TimeoutExpired:
        print(f"[BLUR] 타임아웃 ({timeout}초)")
        return input_path
    except Exception as e:
        print(f"[BLUR] 오류: {e}")
        return input_path

def download_single_video(video_id: str, output_dir: Path = VIDEO_OUTPUT_DIR,
                           max_height: int = 1080, timeout: int = 120) -> DownloadResult:
    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = output_dir / f"{video_id}.mp4"
    if out_path.exists() and out_path.stat().st_size > 10_000:
        return DownloadResult(video_id=video_id, status="skip",
                              file_path=str(out_path), file_size=out_path.stat().st_size)
    if not _check_ytdlp():
        return DownloadResult(video_id=video_id, status="error",
                              error="yt-dlp 미설치 → pip install yt-dlp")
    url = f"https://www.youtube.com/watch?v={video_id}"
    cmd = [
        "yt-dlp",
        "-f", f"bestvideo[height<={max_height}][ext=mp4]+bestaudio[ext=m4a]/best[height<={max_height}][ext=mp4]/best",
        "--merge-output-format", "mp4",
        "--no-playlist", "--no-warnings",
        "-o", str(out_path), url,
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if result.returncode != 0:
            return DownloadResult(video_id=video_id, status="error",
                                  error=result.stderr.strip()[:300])
        if not out_path.exists():
            return DownloadResult(video_id=video_id, status="error",
                                  error="파일이 생성되지 않았습니다")
        return DownloadResult(video_id=video_id, status="ok",
                              file_path=str(out_path), file_size=out_path.stat().st_size)
    except subprocess.TimeoutExpired:
        return DownloadResult(video_id=video_id, status="error",
                              error=f"타임아웃 ({timeout}초 초과)")
    except Exception as e:
        return DownloadResult(video_id=video_id, status="error", error=str(e))


# ═══════════════════════════════════════════════════════════════
# MODULE 7: Audio Transcription (faster-whisper, 로컬 무료)
# ═══════════════════════════════════════════════════════════════
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"
_whisper_model = None

def _get_whisper_model():
    global _whisper_model
    if _whisper_model is None:
        from faster_whisper import WhisperModel
        _whisper_model = WhisperModel("base", device="cpu", compute_type="int8")
        print("[WHISPER] 모델 로드 완료 (base)")
    return _whisper_model


def transcribe_audio(video_path: str, **kwargs) -> dict:
    """영상에서 오디오를 추출하고 faster-whisper로 로컬 전사 (무료, API 키 불필요)"""
    # 1. FFmpeg로 오디오 추출 (mp3, 최대 60초)
    tmp_audio = tempfile.mktemp(suffix=".mp3")
    cmd = [
        "ffmpeg", "-y", "-i", video_path,
        "-vn", "-acodec", "libmp3lame", "-ar", "16000", "-ac", "1",
        "-t", "60", tmp_audio,
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if r.returncode != 0 or not os.path.exists(tmp_audio):
            return {"status": "error", "text": "", "language": "", "error": "오디오 추출 실패"}
    except Exception as e:
        return {"status": "error", "text": "", "language": "", "error": str(e)}

    # 2. faster-whisper 로컬 전사
    try:
        model = _get_whisper_model()
        segs_iter, info = model.transcribe(tmp_audio, beam_size=5)
        segments = []
        texts = []
        for seg in segs_iter:
            segments.append({
                "start": round(seg.start, 1),
                "end": round(seg.end, 1),
                "text": seg.text.strip(),
            })
            texts.append(seg.text.strip())
        full_text = " ".join(texts)
        lang = info.language or "unknown"
        return {"status": "ok", "text": full_text, "language": lang, "segments": segments}
    except Exception as e:
        return {"status": "error", "text": "", "language": "", "error": str(e)}
    finally:
        if os.path.exists(tmp_audio):
            os.remove(tmp_audio)


# ═══════════════════════════════════════════════════════════════
# MODULE 8: Video Text Detection & Removal (EasyOCR + OpenCV)
# ═══════════════════════════════════════════════════════════════
_ocr_reader = None

def _get_ocr_reader():
    global _ocr_reader
    if _ocr_reader is None:
        import easyocr
        _ocr_reader = easyocr.Reader(["en", "ko"], gpu=False, verbose=False)
    return _ocr_reader


def detect_text_regions(video_path: str, sample_count: int = 5) -> list:
    """영상에서 샘플 프레임을 추출하고 OCR로 텍스트 영역 감지 (별도 프로세스)"""
    # OMP 포크 문제를 피하기 위해 별도 subprocess에서 OCR 실행
    script = '''
import sys, json, os, tempfile, subprocess, shutil
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"
os.environ["OMP_NUM_THREADS"] = "1"

video_path = sys.argv[1]
sample_count = int(sys.argv[2])

# FFprobe
try:
    pr = subprocess.run(
        ["ffprobe", "-v", "quiet", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,duration,nb_frames",
         "-show_entries", "format=duration", "-of", "json", video_path],
        capture_output=True, text=True, timeout=10)
    info = json.loads(pr.stdout)
    stream = info.get("streams", [{}])[0]
    width = int(stream.get("width", 1080))
    height = int(stream.get("height", 1920))
    duration = float(stream.get("duration", 0) or info.get("format", {}).get("duration", 30))
except Exception:
    width, height, duration = 1080, 1920, 30.0

# 프레임 추출
tmp_dir = tempfile.mkdtemp(prefix="ocr_frames_")
interval = duration / (sample_count + 1)
timestamps = [interval * (i + 1) for i in range(sample_count)]
frame_files = []
for i, ts in enumerate(timestamps):
    out_img = os.path.join(tmp_dir, f"frame_{i}.jpg")
    try:
        subprocess.run(["ffmpeg", "-y", "-ss", str(ts), "-i", video_path,
                        "-frames:v", "1", "-q:v", "2", out_img],
                       capture_output=True, timeout=10)
        if os.path.exists(out_img):
            frame_files.append((out_img, ts))
    except Exception:
        pass

# EasyOCR
import easyocr
import cv2
reader = easyocr.Reader(["en", "ko"], gpu=False, verbose=False)
all_boxes = []
scale = 2
for fpath, ts in frame_files:
    try:
        img = cv2.imread(fpath)
        if img is None: continue
        h0, w0 = img.shape[:2]
        small = cv2.resize(img, (w0 // scale, h0 // scale))
        results = reader.readtext(small, paragraph=False)
        for (bbox, text, conf) in results:
            if conf < 0.25 or len(text.strip()) < 2: continue
            xs = [p[0] * scale for p in bbox]
            ys = [p[1] * scale for p in bbox]
            all_boxes.append({
                "x1": int(min(xs)), "y1": int(min(ys)),
                "x2": int(max(xs)), "y2": int(max(ys)),
                "text": text.strip(), "conf": round(conf, 2),
                "time": round(ts, 1)})
    except Exception:
        continue

shutil.rmtree(tmp_dir, ignore_errors=True)
print(json.dumps({"boxes": all_boxes, "width": width, "height": height}))
'''
    try:
        # venv python에 easyocr 설치됨 — 시스템 python에는 없을 수 있음
        venv_py = Path(__file__).parent / ".venv" / "bin" / "python3"
        py_exec = str(venv_py) if venv_py.exists() else sys.executable
        result = subprocess.run(
            [py_exec, "-c", script, video_path, str(sample_count)],
            capture_output=True, text=True, timeout=120,
            env={**os.environ, "KMP_DUPLICATE_LIB_OK": "TRUE", "OMP_NUM_THREADS": "1"},
        )
        if result.returncode != 0:
            print(f"[OCR subprocess] stderr: {result.stderr[-300:]}")
            return []
        # stdout에서 마지막 JSON 라인 파싱
        for line in reversed(result.stdout.strip().split("\n")):
            line = line.strip()
            if line.startswith("{"):
                data = json.loads(line)
                boxes = data.get("boxes", [])
                width = data.get("width", 1080)
                height = data.get("height", 1920)
                merged = _merge_text_regions(boxes, width, height)
                return merged
        return []
    except subprocess.TimeoutExpired:
        print("[OCR] 타임아웃 (120초)")
        return []
    except Exception as e:
        print(f"[OCR] 오류: {e}")
        return []


def _merge_text_regions(boxes: list, img_w: int, img_h: int, threshold: float = 0.3) -> list:
    """겹치거나 가까운 텍스트 영역을 병합"""
    if not boxes:
        return []

    # 영역별로 그룹핑 (IoU 기반)
    regions = []
    for b in boxes:
        merged = False
        for r in regions:
            # 겹침 체크
            ox1 = max(r["x1"], b["x1"])
            oy1 = max(r["y1"], b["y1"])
            ox2 = min(r["x2"], b["x2"])
            oy2 = min(r["y2"], b["y2"])
            if ox1 < ox2 and oy1 < oy2:
                r["x1"] = min(r["x1"], b["x1"])
                r["y1"] = min(r["y1"], b["y1"])
                r["x2"] = max(r["x2"], b["x2"])
                r["y2"] = max(r["y2"], b["y2"])
                r["texts"].add(b["text"])
                r["count"] += 1
                merged = True
                break
        if not merged:
            regions.append({
                "x1": b["x1"], "y1": b["y1"], "x2": b["x2"], "y2": b["y2"],
                "texts": {b["text"]}, "count": 1,
            })

    # 패딩 추가 및 정규화
    result = []
    for r in regions:
        pad = 10
        result.append({
            "x1": max(0, r["x1"] - pad),
            "y1": max(0, r["y1"] - pad),
            "x2": min(img_w, r["x2"] + pad),
            "y2": min(img_h, r["y2"] + pad),
            "texts": list(r["texts"]),
            "frequency": r["count"],
        })
    return result


def remove_text_from_video(video_path: str, regions: list,
                            output_path: str = "", timeout: int = 300) -> str:
    """FFmpeg를 사용하여 텍스트 영역을 강력하게 블러 처리 (프레임 전체 적용)"""
    if not regions:
        return video_path

    input_p = Path(video_path)
    if not output_path:
        output_path = str(input_p.parent / f"{input_p.stem}_textremoved.mp4")

    out_p = Path(output_path)
    if out_p.exists() and out_p.stat().st_size > 10_000:
        return output_path

    if not _check_ffmpeg():
        return video_path

    # 영상 해상도 가져오기
    probe_cmd = ["ffprobe", "-v", "quiet", "-select_streams", "v:0",
                 "-show_entries", "stream=width,height", "-of", "csv=p=0", video_path]
    try:
        pr = subprocess.run(probe_cmd, capture_output=True, text=True, timeout=5)
        parts = pr.stdout.strip().split(",")
        vw, vh = int(parts[0]), int(parts[1])
    except Exception:
        vw, vh = 1080, 1920
    print(f"[TEXT-REMOVE] 영상 해상도: {vw}x{vh}")

    # 패딩 추가 + 짝수 정렬 + 범위 클램프
    rects = []
    for r in regions:
        pad = 15
        x1 = max(0, r["x1"] - pad) & ~1
        y1 = max(0, r["y1"] - pad) & ~1
        x2 = min(vw, r["x2"] + pad)
        y2 = min(vh, r["y2"] + pad)
        w = x2 - x1
        h = y2 - y1
        if w % 2 != 0: w += 1
        if h % 2 != 0: h += 1
        if x1 + w > vw: w = vw - x1
        if y1 + h > vh: h = vh - y1
        if w % 2 != 0: w -= 1
        if h % 2 != 0: h -= 1
        if w > 0 and h > 0:
            rects.append((x1, y1, w, h))

    n = len(rects)
    # split=N+1 → N개 crop+blur + 1개 원본, 순차 overlay
    splits = f"[0:v]split={n+1}[orig]" + "".join(f"[r{i}]" for i in range(n))
    crops = ";".join(
        f"[r{i}]crop={w}:{h}:{x}:{y},avgblur=40[b{i}]"
        for i, (x, y, w, h) in enumerate(rects)
    )
    overlays = ""
    prev = "orig"
    for i, (x, y, w, h) in enumerate(rects):
        out = f"t{i}" if i < n - 1 else "out"
        overlays += f";[{prev}][b{i}]overlay={x}:{y}[{out}]"
        prev = out

    filter_complex = f"{splits};{crops}{overlays}"
    cmd = [
        "ffmpeg", "-y", "-i", video_path,
        "-filter_complex", filter_complex,
        "-map", "[out]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-c:a", "copy", "-movflags", "+faststart",
        output_path,
    ]

    print(f"[TEXT-REMOVE] {len(rects)}개 영역 블러(모자이크) 처리 중...")
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if result.returncode != 0:
            print(f"[TEXT-REMOVE] FFmpeg 실패: {result.stderr[-300:]}")
            return video_path
        print(f"[TEXT-REMOVE] 완료: {output_path}")
        return output_path
    except Exception as e:
        print(f"[TEXT-REMOVE] 오류: {e}")
        return video_path


# ═══════════════════════════════════════════════════════════════
# FASTAPI APP
# ═══════════════════════════════════════════════════════════════
app = FastAPI(
    title="YouTube Shorts Studio API",
    description="URL 분석 → 저작권 → 콘텐츠 분석 → 대본 → TTS → 렌더링",
    version="9.0.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
)

# v2 API 라우터 등록
from app.routers.tts import router as tts_router
from app.routers.project import router as project_router
from app.routers.script import router as script_router
from app.routers.audio import router as audio_router
from app.routers.subtitle import router as subtitle_router
from app.routers.export import router as export_router
app.include_router(tts_router)
app.include_router(project_router)
app.include_router(script_router)
app.include_router(audio_router)
app.include_router(subtitle_router)
app.include_router(export_router)

# Static 파일 서빙 (JS/CSS 모듈)
from fastapi.staticfiles import StaticFiles
_static_dir = Path(__file__).parent / "static"
if _static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(_static_dir)), name="static")

RESULTS_DIR = Path("output/results")
RESULTS_DIR.mkdir(parents=True, exist_ok=True)
_job_results: dict = {}
_job_progress: dict = {}  # job_id → {"step": 1, "label": "...", "total": 7}


# ═══════════════════════════════════════════════════════════════
# STEP 1: /analyze — 저작권 판별만 (영상 정보 + 저작권)
# ═══════════════════════════════════════════════════════════════
@app.post("/analyze")
async def analyze_video(req: AnalyzeRequest, bg: BackgroundTasks):
    """STEP 1: 영상 정보 조회 + 저작권 판별만 수행"""
    if not YOUTUBE_API_KEY:
        raise HTTPException(500, ".env에 YOUTUBE_API_KEY가 없습니다")
    try:
        video_id = extract_video_id(req.youtube_url)
    except ValueError as e:
        raise HTTPException(400, str(e))

    job_id = str(uuid.uuid4())[:8]

    def _run():
        _job_progress[job_id] = {"step": 1, "label": "영상 정보 조회 중...", "total": 2}
        try:
            print(f"\n{'='*55}")
            print(f"[STEP 1: 저작권 판별] video_id={video_id}")
            print(f"{'='*55}")

            # 영상 정보 조회
            print("[1/2] 영상 정보 조회 중...")
            video_info = fetch_video_info(video_id)
            print(f"  → {video_info['title'][:50]}")

            # 저작권 판별
            _job_progress[job_id] = {"step": 2, "label": "저작권 판별 중...", "total": 2}
            print("[2/2] 저작권 판별 중...")
            cr = check_copyright(
                video_id      = video_id,
                channel_title = video_info["channel_title"],
                description   = video_info["description"],
                license_field = video_info["license"],
                tags          = video_info.get("tags", []),
                channel_id    = video_info.get("channel_id", ""),
            )
            icon = {"SAFE":"✅","CAUTION":"⚠️","RISKY":"🔶","REJECT":"❌"}.get(cr.verdict,"?")
            print(f"  {icon} [{cr.verdict}] {cr.reason}")

            result = {
                "job_id":     job_id,
                "video_id":   video_id,
                "analyzed_at": datetime.now().isoformat(),
                "video_info": video_info,
                "copyright": {
                    "verdict":          cr.verdict,
                    "reason":           cr.reason,
                    "risk_signals":     cr.risk_signals,
                    "action":           cr.action,
                    "log_line":         cr.log_line,
                    "is_reupload":      cr.is_reupload,
                    "reupload_signals": cr.reupload_signals,
                    "original_hints":   cr.original_hints,
                },
                # 아래 필드는 후속 단계에서 채워짐
                "origin_check":   None,
                "transcription":  None,
                "text_regions":   [],
                "comment_status": "pending",
                "comments":       [],
                "analysis":       None,
                "script":         "",
                "tts_result":     None,
                "download":       None,
                "selected_voice": None,
            }
            print(f"[STEP 1 완료] 저작권={cr.verdict}")

        except Exception as e:
            print(f"[STEP 1 오류] {e}")
            traceback.print_exc()
            result = {"job_id": job_id, "video_id": video_id, "error": str(e), "status": "failed"}

        _job_results[job_id] = result
        _job_progress.pop(job_id, None)
        (RESULTS_DIR / f"{job_id}.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2)
        )

    bg.add_task(_run)
    return {"job_id": job_id, "video_id": video_id,
            "message": f"GET /analyze/status?job_id={job_id} 로 결과 확인"}


# ═══════════════════════════════════════════════════════════════
# STEP 2: /analyze/content — 콘텐츠 분석 (댓글, 음성분석, 원작자)
# ═══════════════════════════════════════════════════════════════
class ContentAnalyzeRequest(BaseModel):
    job_id:         str
    fetch_comments: bool = True
    max_comments:   int  = 20

_content_progress: dict = {}

@app.post("/analyze/content")
async def analyze_content_step(req: ContentAnalyzeRequest, bg: BackgroundTasks):
    """STEP 2: 댓글 수집 + 음성 분석 + 콘텐츠 분석 + 원작자 추정"""
    # 기존 STEP 1 결과 로드
    result = _job_results.get(req.job_id)
    if not result:
        path = RESULTS_DIR / f"{req.job_id}.json"
        if path.exists():
            result = json.loads(path.read_text())
        else:
            raise HTTPException(404, "STEP 1 결과를 찾을 수 없습니다")

    video_id = result["video_id"]
    video_info = result["video_info"]

    def _run():
        try:
            print(f"\n{'='*55}")
            print(f"[STEP 2: 콘텐츠 분석] video_id={video_id}")
            print(f"{'='*55}")

            # 1. 댓글 수집
            _content_progress[req.job_id] = {"step": 1, "label": "댓글 수집 중...", "total": 4}
            comment_data = {"comments": [], "status": "skipped", "reason": "비활성화"}
            if req.fetch_comments:
                print("[1/4] 댓글 수집 중...")
                comment_data = fetch_comments(video_id, req.max_comments)
                print(f"  → {comment_data['reason']}")

            # 2. 영상 다운로드 + 음성 분석
            _content_progress[req.job_id] = {"step": 2, "label": "음성 분석 중 (Whisper)...", "total": 4}
            print("[2/4] 음성 분석 중 (Whisper)...")
            transcription = {"status": "skip", "text": "", "language": ""}
            dl = download_single_video(video_id)
            if dl.status in ("ok", "skip") and dl.file_path:
                transcription = transcribe_audio(dl.file_path)
                if transcription["status"] == "ok":
                    print(f"  → 언어: {transcription.get('language','?')} | {transcription['text'][:60]}...")
                else:
                    print(f"  → {transcription.get('error', '실패')}")

            # 3. 콘텐츠 분석
            _content_progress[req.job_id] = {"step": 3, "label": "콘텐츠 분석 중...", "total": 4}
            print("[3/4] 콘텐츠 분석 중...")
            analysis = analyze_content(video_info, comment_data["comments"], transcription)
            print("  → 분석 완료")

            # 4. 원작자 추정
            _content_progress[req.job_id] = {"step": 4, "label": "원작자 추정 중...", "total": 4}
            print("[4/4] 원작자 추정 중...")
            origin = find_original_creator(
                video_id=video_id, title=video_info["title"],
                channel_id=video_info["channel_id"], published_at=video_info["published_at"],
            )
            print(f"  → {origin['reason']}")

            # 결과를 기존 job에 병합
            result["origin_check"]   = origin
            result["transcription"]  = transcription
            result["comment_status"] = comment_data["status"]
            result["comment_reason"] = comment_data["reason"]
            result["comments"]       = comment_data["comments"]
            result["analysis"]       = analysis
            result["download"]       = {"status": dl.status, "file_path": dl.file_path, "file_size": dl.file_size}

            print(f"[STEP 2 완료]")

        except Exception as e:
            print(f"[STEP 2 오류] {e}")
            traceback.print_exc()
            result["content_error"] = str(e)

        _job_results[req.job_id] = result
        _content_progress.pop(req.job_id, None)
        (RESULTS_DIR / f"{req.job_id}.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2)
        )

    bg.add_task(_run)
    return {"status": "started", "job_id": req.job_id}

@app.get("/analyze/content/status")
async def content_status(job_id: str = Query(...)):
    prog = _content_progress.get(job_id)
    if prog:
        return {"status": "running", "progress": prog}
    result = _job_results.get(job_id)
    if result and result.get("analysis"):
        return {"status": "done"}
    return {"status": "pending"}


# ── /analyze/status ───────────────────────────────────────────
@app.get("/analyze/status")
async def analyze_status(job_id: str = Query(...)):
    result = _job_results.get(job_id)
    if not result:
        path = RESULTS_DIR / f"{job_id}.json"
        if path.exists():
            result = json.loads(path.read_text())
        else:
            # 진행 중인 경우 progress 반환
            prog = _job_progress.get(job_id)
            if prog:
                return {"status": "running", "job_id": job_id, "progress": prog}
            return {"status": "running_or_not_found", "job_id": job_id}
    # 완료 시 progress 정리
    _job_progress.pop(job_id, None)
    return {"status": "done", **result}


# ── /history ─────────────────────────────────────────────────
@app.get("/history")
async def get_history(limit: int = Query(20, ge=1, le=100)):
    """
    ③ 이전 분석 결과 목록 조회 (최신순)
    """
    files = sorted(
        RESULTS_DIR.glob("*.json"),
        key=lambda f: f.stat().st_mtime,
        reverse=True,
    )[:limit]

    history = []
    for f in files:
        try:
            data = json.loads(f.read_text())
            vi   = data.get("video_info", {})
            cr   = data.get("copyright", {})
            history.append({
                "job_id":      data.get("job_id", f.stem),
                "video_id":    data.get("video_id", ""),
                "title":       vi.get("title", "(제목 없음)"),
                "channel":     vi.get("channel_title", ""),
                "thumbnail":   vi.get("thumbnail_url", ""),
                "verdict":     cr.get("verdict", ""),
                "script":      data.get("script", ""),
                "has_tts":     bool(data.get("tts_result")),
                "analyzed_at": data.get("analyzed_at", ""),
                "error":       data.get("error", ""),
            })
        except Exception:
            continue

    return {"history": history, "total": len(history)}


# ── /script/save ─────────────────────────────────────────────
@app.post("/script/save")
async def save_script(req: ScriptSaveRequest):
    """
    ① 대본 저장 — 결과 JSON의 script 필드 업데이트
    대시보드에서 수정한 대본을 서버에 저장
    """
    result_path = RESULTS_DIR / f"{req.job_id}.json"

    # 메모리 캐시 업데이트
    if req.job_id in _job_results:
        _job_results[req.job_id]["script"] = req.script

    # JSON 파일 업데이트
    if result_path.exists():
        data = json.loads(result_path.read_text())
        data["script"] = req.script
        result_path.write_text(json.dumps(data, ensure_ascii=False, indent=2))
        return {"status": "ok", "job_id": req.job_id, "script_length": len(req.script)}

    raise HTTPException(404, f"job_id를 찾을 수 없습니다: {req.job_id}")


class SubtitleSaveRequest(BaseModel):
    job_id: str
    video_id: str
    srt_content: str

SUBTITLE_DIR = Path("output/subtitles")
SUBTITLE_DIR.mkdir(parents=True, exist_ok=True)

@app.post("/subtitle/save")
async def save_subtitle(req: SubtitleSaveRequest):
    """자막 SRT 저장"""
    srt_path = SUBTITLE_DIR / f"{req.video_id}.srt"
    srt_path.write_text(req.srt_content, encoding="utf-8")
    print(f"[SUBTITLE] SRT 저장: {srt_path} ({len(req.srt_content)} bytes)")
    return {"status": "ok", "path": str(srt_path), "size": len(req.srt_content)}


def _get_audio_duration(path: str) -> float:
    """FFmpeg로 오디오 파일 길이(초) 측정"""
    try:
        cmd = ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
               "-of", "default=noprint_wrappers=1:nokey=1", path]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        return float(r.stdout.strip()) if r.returncode == 0 else 0
    except Exception:
        return 0


def _resync_srt_to_audio(srt_path: str, audio_duration: float):
    """
    SRT 자막 타이밍을 TTS 오디오 길이에 맞게 재배분.
    각 자막의 글자 수 비율로 시간을 배정 → 음성과 자막이 동기화됨.
    """
    import re
    entries = _parse_srt(srt_path)
    if not entries or audio_duration <= 0:
        return

    # 각 자막의 글자 수 계산
    total_chars = sum(len(e["text"]) for e in entries)
    if total_chars == 0:
        return

    # 글자 수 비율로 시간 배분
    current = 0.0
    new_entries = []
    for e in entries:
        ratio = len(e["text"]) / total_chars
        dur = ratio * audio_duration
        new_entries.append({
            "index": e["index"],
            "start": current,
            "end": current + dur,
            "text": e["text"],
        })
        current += dur

    # SRT 파일 덮어쓰기
    srt_lines = []
    for e in new_entries:
        srt_lines.append(str(e["index"]))
        srt_lines.append(f"{_srt_time(e['start'])} --> {_srt_time(e['end'])}")
        srt_lines.append(e["text"])
        srt_lines.append("")

    Path(srt_path).write_text("\n".join(srt_lines), encoding="utf-8")
    print(f"[RESYNC] {len(new_entries)}줄 자막 → {audio_duration:.1f}초에 재배분")


# ── /tts/convert ─────────────────────────────────────────────
@app.post("/tts/convert")
async def api_tts(req: TTSRequest):
    try:
        # v2: 엔진/음성 지정 시 Provider 사용
        engine = getattr(req, 'engine', 'edge-tts') or 'edge-tts'
        voice_id = getattr(req, 'voice_id', '') or ''

        if engine != 'edge-tts' and voice_id:
            from app.services.tts.registry import get_provider
            provider = get_provider(engine)
            out_path = str(MP3_OUTPUT_DIR / f"{req.video_id}.mp3")
            MP3_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            rate_str = getattr(req, 'rate', '+25%') or '+25%'
            speed = 1.0 + int(rate_str.replace('%','').replace('+','') or '0') / 100
            path = await provider.generate(req.script, voice_id, out_path, speed=speed)
        elif voice_id:
            # edge-tts + voice_id 직접 지정
            out_path = str(MP3_OUTPUT_DIR / f"{req.video_id}.mp3")
            MP3_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            print(f"[TTS] edge-tts voice_id={voice_id}, rate={req.rate}")
            await _tts_async(req.script, out_path, voice_id, rate=req.rate)
            path = out_path
        else:
            path = await convert_to_mp3(req.script, req.video_id, req.lang, req.gender, req.rate)

        # job 결과에 tts 반영
        tts_data = {"script": req.script, "mp3_path": path, "status": "ok"}
        for job in _job_results.values():
            if job.get("video_id") == req.video_id:
                job["tts_result"] = tts_data
                # JSON도 업데이트
                result_path = RESULTS_DIR / f"{job['job_id']}.json"
                if result_path.exists():
                    file_data = json.loads(result_path.read_text())
                    file_data["tts_result"] = tts_data
                    result_path.write_text(json.dumps(file_data, ensure_ascii=False, indent=2))

        # TTS 생성 후 mp3 길이 측정 → 자막 SRT 타이밍 재동기화
        tts_duration = _get_audio_duration(path)
        srt_path = Path("output/subtitles") / f"{req.video_id}.srt"
        if tts_duration > 0 and srt_path.exists():
            _resync_srt_to_audio(str(srt_path), tts_duration)
            print(f"[TTS] 자막 재동기화 완료: {tts_duration:.1f}초")

        return {"status": "ok", "video_id": req.video_id, "mp3_path": path,
                "duration": tts_duration}
    except Exception as e:
        raise HTTPException(500, str(e))


# ── /tts/audio/{video_id} ─────────────────────────────────────
@app.get("/tts/audio/{video_id}")
async def get_tts_audio(video_id: str):
    mp3_path = MP3_OUTPUT_DIR / f"{video_id}.mp3"
    if not mp3_path.exists():
        raise HTTPException(404, f"MP3 없음: {video_id}.mp3")
    return FileResponse(
        path=str(mp3_path), media_type="audio/mpeg",
        filename=f"{video_id}.mp3",
        headers={"Accept-Ranges": "bytes"},
    )


# ── /download ─────────────────────────────────────────────────
@app.post("/download")
async def api_download(video_id: str = Query(...), max_height: int = Query(1080)):
    r = download_single_video(video_id, max_height=max_height)
    if r.status == "error":
        raise HTTPException(500, r.error)
    return {
        "video_id":  r.video_id, "status":   r.status,
        "file_path": r.file_path, "file_size": r.file_size,
        "size_mb":   round(r.file_size / 1_000_000, 2),
    }


# ── /script/generate ─────────────────────────────────────────
@app.post("/script/generate")
async def generate_script(req: ScriptRequest):
    api_key = req.openai_api_key or OPENAI_API_KEY
    if not api_key:
        raise HTTPException(500, "OPENAI_API_KEY가 없습니다")

    system_prompt = """너는 해외 바이럴 쇼츠 영상의 한국어 대본 작가야.
영상 정보와 댓글을 분석해서 한국 시청자를 위한 쇼츠 나레이션 대본을 작성해.

[대본 작성 규칙]
1. 전체 길이 30초 이내 (약 150~200자)
2. 갈래를 자동 판단: 썰형(일상/스토리), 정보형(지식/팁), 사건형(충격/뉴스)
3. 분위기를 자동 판단: 웃김, 소름, 정보, 충격, 감동 등
4. 첫 문장: 강렬한 훅 — 시청자가 스크롤을 멈추게 만드는 문장
5. 중간: 영상의 핵심 내용과 댓글의 반응을 반영한 요약
6. 마지막: 감탄/반응/공감 유도 문장
7. 구어체, 자연스러운 한국어, 해시태그·이모지 없이
8. 나레이션 텍스트만 출력 (설명·메모 없이)"""

    trans_section = ""
    if req.transcription_text:
        trans_section = f"\n[음성 분석 결과]\n{req.transcription_text[:500]}\n"

    user_content = (
        f"이 영상 한국 쇼츠용 대본으로 만들어줘\n"
        f"{trans_section}\n"
        f"[인기 댓글]\n{req.comment_summary or '(없음)'}\n\n"
        f"나레이션 대본만 출력해줘 (설명 없이)."
    )
    try:
        resp = requests.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": "gpt-4o",
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user",   "content": user_content},
                ],
                "max_tokens": 400, "temperature": 0.85,
            },
            timeout=30,
        )
        if resp.status_code == 429:
            raise HTTPException(429, "OpenAI 요청 한도 초과 — 잠시 후 재시도")
        if resp.status_code != 200:
            raise HTTPException(resp.status_code, f"OpenAI 오류: {resp.text[:200]}")
        script = resp.json()["choices"][0]["message"]["content"].strip()
        return {"video_id": req.video_id, "script": script, "status": "ok"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e))


# ── /render (FFmpeg 기반) ─────────────────────────────────────
RENDERED_DIR = Path("output/rendered")
RENDERED_DIR.mkdir(parents=True, exist_ok=True)
CAPCUT_DIR   = Path("output/capcut")
CAPCUT_DIR.mkdir(parents=True, exist_ok=True)
PROGRESS_DIR = Path("output/progress")
PROGRESS_DIR.mkdir(parents=True, exist_ok=True)
_render_jobs: dict = {}

# ── FFmpeg 렌더링 엔진 ───────────────────────────────────────
def _write_progress(progress_file: str, stage: str, percent: int):
    """렌더링 진행률 파일 기록"""
    try:
        Path(progress_file).write_text(json.dumps({"stage": stage, "percent": percent, "ts": time.time()}))
    except Exception:
        pass

def _get_video_duration(video_path: str) -> float:
    """FFprobe로 영상 길이(초) 가져오기"""
    cmd = ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
           "-of", "default=noprint_wrappers=1:nokey=1", video_path]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        return float(r.stdout.strip())
    except Exception:
        return 30.0

def _hex_to_rgb(hex_str: str) -> tuple:
    """#RRGGBB → (R, G, B)"""
    hex_str = hex_str.lstrip("#")
    if len(hex_str) == 6:
        return tuple(int(hex_str[i:i+2], 16) for i in (0, 2, 4))
    return (255, 255, 255)

# 상단 제목 프리셋
TITLE_PRESETS = {
    "shorts-bold": {
        "name": "Shorts Bold (노란/흰)",
        "bg_color": "#000000", "bg_opacity": 100,
        "height": 280, "padding_top": 50, "padding_bottom": 30,
        "font_size_l1": 64, "font_size_l2": 58,
        "font_weight": "bold",
        "color_l1": "#FFE600", "color_l2": "#FFFFFF",
        "align": "center", "letter_spacing": -1,
        "line_height": 80,
        "shadow": True, "shadow_offset": 2, "shadow_color": "#000000",
        "stroke": False, "stroke_width": 0, "stroke_color": "#000000",
    },
    "hook-classic": {
        "name": "Hook Headline Classic",
        "bg_color": "#1a1a2e", "bg_opacity": 95,
        "height": 280, "padding_top": 45, "padding_bottom": 30,
        "font_size_l1": 60, "font_size_l2": 54,
        "font_weight": "bold",
        "color_l1": "#FF6B6B", "color_l2": "#EEEEEE",
        "align": "center", "letter_spacing": 0,
        "line_height": 78,
        "shadow": True, "shadow_offset": 3, "shadow_color": "#000000",
        "stroke": False, "stroke_width": 0, "stroke_color": "#000000",
    },
    "drama-hook": {
        "name": "Drama Hook Style",
        "bg_color": "#0d0d0d", "bg_opacity": 100,
        "height": 300, "padding_top": 55, "padding_bottom": 35,
        "font_size_l1": 68, "font_size_l2": 52,
        "font_weight": "bold",
        "color_l1": "#00E5FF", "color_l2": "#FFFFFF",
        "align": "center", "letter_spacing": -2,
        "line_height": 82,
        "shadow": True, "shadow_offset": 3, "shadow_color": "#003344",
        "stroke": True, "stroke_width": 2, "stroke_color": "#001122",
    },
}

def _generate_title_image(title: str, width: int = 1080, height: int = 280,
                            output_path: str = "/tmp/title_bar.png",
                            style: dict = None):
    """Pillow로 제목 바 이미지 생성 — 스타일 커스터마이징 지원"""
    s = {**TITLE_PRESETS["shorts-bold"], **(style or {})}

    bar_height = s.get("height", height)
    bg_rgb = _hex_to_rgb(s.get("bg_color", "#000000"))
    bg_alpha = int(s.get("bg_opacity", 100) * 255 / 100)
    img = Image.new("RGBA", (width, bar_height), (*bg_rgb, bg_alpha))
    draw = ImageDraw.Draw(img)

    # 한글 폰트
    font_paths = [
        "/System/Library/Fonts/AppleSDGothicNeo.ttc",
        "/System/Library/Fonts/Supplemental/AppleGothic.ttf",
        "/Library/Fonts/NanumGothicBold.ttf",
    ]
    font_path = None
    for fp in font_paths:
        if os.path.exists(fp):
            font_path = fp
            break

    fs1 = s.get("font_size_l1", 64)
    fs2 = s.get("font_size_l2", 58)
    try:
        font_l1 = ImageFont.truetype(font_path, fs1) if font_path else ImageFont.load_default()
        font_l2 = ImageFont.truetype(font_path, fs2) if font_path else ImageFont.load_default()
    except Exception:
        font_l1 = ImageFont.load_default()
        font_l2 = ImageFont.load_default()

    color_l1 = _hex_to_rgb(s.get("color_l1", "#FFE600"))
    color_l2 = _hex_to_rgb(s.get("color_l2", "#FFFFFF"))
    shadow = s.get("shadow", True)
    shadow_off = s.get("shadow_offset", 2)
    shadow_rgb = _hex_to_rgb(s.get("shadow_color", "#000000"))
    stroke = s.get("stroke", False)
    stroke_w = s.get("stroke_width", 0) if stroke else 0
    stroke_rgb = _hex_to_rgb(s.get("stroke_color", "#000000"))
    align = s.get("align", "center")
    line_h = s.get("line_height", 80)

    lines = title.split("\n") if title else [""]
    y_offset = s.get("padding_top", 50)

    for i, line in enumerate(lines[:3]):
        font = font_l1 if i == 0 else font_l2
        color = color_l1 if i == 0 else color_l2
        bbox = draw.textbbox((0, 0), line, font=font)
        tw = bbox[2] - bbox[0]

        if align == "center":
            x = (width - tw) // 2
        elif align == "left":
            x = 40
        else:
            x = width - tw - 40

        # 그림자
        if shadow and shadow_off > 0:
            draw.text((x + shadow_off, y_offset + shadow_off), line, font=font, fill=shadow_rgb)

        # 외곽선 (stroke)
        if stroke_w > 0:
            for dx in range(-stroke_w, stroke_w + 1):
                for dy in range(-stroke_w, stroke_w + 1):
                    if dx != 0 or dy != 0:
                        draw.text((x + dx, y_offset + dy), line, font=font, fill=stroke_rgb)

        draw.text((x, y_offset), line, font=font, fill=color)
        y_offset += line_h

    img.save(output_path)
    return output_path


def _generate_bottom_bar(channel: str = "", width: int = 1080, height: int = 360,
                          output_path: str = "/tmp/bottom_bar.png"):
    """Pillow로 하단 저작권 바 이미지 생성"""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 255))
    draw = ImageDraw.Draw(img)

    if channel:
        font_paths = [
            "/System/Library/Fonts/AppleSDGothicNeo.ttc",
            "/System/Library/Fonts/Supplemental/AppleGothic.ttf",
        ]
        font_path = None
        for fp in font_paths:
            if os.path.exists(fp):
                font_path = fp
                break
        try:
            font = ImageFont.truetype(font_path, 30) if font_path else ImageFont.load_default()
        except Exception:
            font = ImageFont.load_default()

        text = f"© {channel}"
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = bbox[2] - bbox[0]
        x = (width - tw) // 2
        draw.text((x, 160), text, font=font, fill=(153, 153, 153))

    img.save(output_path)
    return output_path


def _srt_to_ass(srt_path: str, ass_path: str):
    """SRT를 ASS 자막 포맷으로 변환 (스타일 내장)"""
    import re
    header = """[Script Info]
Title: Shorts Subtitle
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Noto Sans KR,44,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,3,1,2,20,20,420,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    with open(srt_path, 'r', encoding='utf-8') as f:
        content = f.read().strip()

    blocks = re.split(r'\n\s*\n', content)
    for block in blocks:
        lines = block.strip().split('\n')
        if len(lines) < 3:
            continue
        # 타임코드 파싱: 00:00:01,500 --> 00:00:03,200
        tc_match = re.match(r'(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})', lines[1])
        if not tc_match:
            continue
        g = tc_match.groups()
        start = f"{g[0]}:{g[1]}:{g[2]}.{g[3][:2]}"
        end = f"{g[4]}:{g[5]}:{g[6]}.{g[7][:2]}"
        text = '\\N'.join(lines[2:])  # ASS 줄바꿈
        events.append(f"Dialogue: 0,{start},{end},Default,,0,0,0,,{text}")

    with open(ass_path, 'w', encoding='utf-8') as f:
        f.write(header)
        f.write('\n'.join(events) + '\n')

    print(f"[SRT→ASS] {len(events)}줄 변환: {ass_path}")


def _parse_srt(srt_path: str) -> list:
    """SRT 파일 파싱 → [{index, start, end, text}]"""
    import re
    entries = []
    try:
        with open(srt_path, 'r', encoding='utf-8') as f:
            content = f.read().strip()
        blocks = re.split(r'\n\s*\n', content)
        for block in blocks:
            lines = block.strip().split('\n')
            if len(lines) < 3:
                continue
            tc = re.match(r'(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})', lines[1])
            if not tc:
                continue
            g = tc.groups()
            start = int(g[0])*3600 + int(g[1])*60 + int(g[2]) + int(g[3])/1000
            end = int(g[4])*3600 + int(g[5])*60 + int(g[6]) + int(g[7])/1000
            text = ' '.join(lines[2:]).strip()
            entries.append({"index": len(entries)+1, "start": start, "end": end, "text": text})
    except Exception as e:
        print(f"[SRT] 파싱 오류: {e}")
    return entries


def _generate_subtitle_image(text: str, output_path: str,
                              width: int = 1080, height: int = 120):
    """자막 텍스트를 투명 배경 PNG 이미지로 생성"""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    font_paths = [
        "/System/Library/Fonts/AppleSDGothicNeo.ttc",
        "/System/Library/Fonts/Supplemental/AppleGothic.ttf",
    ]
    font_path = None
    for fp in font_paths:
        if os.path.exists(fp):
            font_path = fp
            break
    try:
        font = ImageFont.truetype(font_path, 42) if font_path else ImageFont.load_default()
    except Exception:
        font = ImageFont.load_default()

    # 텍스트 크기 측정
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    x = (width - tw) // 2
    y = (height - th) // 2

    # 반투명 검정 배경 박스
    pad = 12
    draw.rounded_rectangle(
        [x - pad, y - pad, x + tw + pad, y + th + pad],
        radius=10, fill=(0, 0, 0, 180)
    )

    # 흰색 텍스트
    draw.text((x, y), text, font=font, fill=(255, 255, 255, 255))

    img.save(output_path)


def ffmpeg_render_shorts(video_path: str, audio_path: str, output_path: str,
                          title: str = "", channel: str = "",
                          subtitle_blur: bool = False,
                          progress_file: str = "",
                          timeout: int = 300,
                          video_id: str = "",
                          title_style: dict = None) -> dict:
    """
    FFmpeg + Pillow로 YouTube Shorts 영상 생성
    - 1080x1920 세로 캔버스
    - 자막 블러 (옵션)
    - 상단 제목 바 (280px, Pillow로 생성)
    - 하단 저작권 바 (360px, Pillow로 생성)
    - TTS 오디오 믹싱
    """
    if not _check_ffmpeg():
        return {"status": "error", "error": "ffmpeg 미설치"}

    _write_progress(progress_file, "준비", 0)

    # 1. 제목/하단 이미지 생성 (Pillow)
    tmp_dir = tempfile.mkdtemp(prefix="shorts_render_")
    title_img = _generate_title_image(title, output_path=f"{tmp_dir}/title.png", style=title_style)
    bottom_img = _generate_bottom_bar(channel, output_path=f"{tmp_dir}/bottom.png")

    _write_progress(progress_file, "렌더링", 5)

    # 2. FFmpeg 필터 빌드
    # 전략: 원본 영상을 1080x1920 전체에 배치 → 상단/하단에 오버레이
    # 이렇게 하면 원본 영상의 자체 제목 위에 훅 타이틀이 "덮어쓰기" 됨
    filters = []

    # 원본 영상을 1080x1920 전체 캔버스에 맞춤
    filters.append("[0:v]scale=1080:1920:force_original_aspect_ratio=decrease,setsar=1[scaled]")

    # 1080x1920 검정 배경 + 영상 중앙 배치
    filters.append(
        "color=black:1080x1920:d=999[canvas];"
        "[canvas][scaled]overlay=(W-w)/2:(H-h)/2[base]"
    )

    # 자막 블러 (옵션) — 영상 하단 15%
    if subtitle_blur:
        filters.append(
            "[base]split[main_v][blur_src];"
            "[blur_src]crop=iw:ih*0.15:0:ih*0.85,boxblur=25:5[blurred];"
            "[main_v][blurred]overlay=0:H*0.85[blurred_base]"
        )
        base_label = "blurred_base"
    else:
        base_label = "base"

    # 상단 훅 타이틀 오버레이 (input 1) — 영상 위에 덮어쓰기
    filters.append(f"[1:v]scale=1080:280[title_bar]")
    filters.append(f"[{base_label}][title_bar]overlay=0:0[with_title]")

    # 하단 저작권 바 오버레이 (input 2) — 영상 하단에 덮어쓰기
    filters.append("[2:v]scale=1080:360[bot_bar]")
    filters.append("[with_title][bot_bar]overlay=0:H-360[composited]")

    # 오디오 존재 여부 미리 확인 (자막 input 인덱스 계산에 필요)
    has_audio = audio_path and os.path.exists(audio_path)

    # 자막: Pillow로 각 자막을 PNG 이미지로 생성 → FFmpeg로 시간 기반 오버레이
    _srt_id = video_id or os.path.basename(video_path).replace('.mp4','')
    srt_file = Path("output/subtitles").resolve() / f"{_srt_id}.srt"
    _sub_entries = _parse_srt(str(srt_file)) if srt_file.exists() and srt_file.stat().st_size > 10 else []

    if _sub_entries:
        print(f"[RENDER] 자막 {len(_sub_entries)}줄 → Pillow 이미지 생성")
        _sub_imgs = []
        for i, entry in enumerate(_sub_entries):
            img_path = f"{tmp_dir}/sub_{i}.png"
            _generate_subtitle_image(entry["text"], img_path)
            _sub_imgs.append({"path": img_path, "start": entry["start"], "end": entry["end"], "idx": i})
    else:
        _sub_imgs = []
        print(f"[RENDER] 자막 SRT 없음 ({srt_file})")

    if _sub_imgs:
        # 자막 이미지들을 추가 input으로 넣고 시간 기반 overlay
        current_label = "composited"
        for si in _sub_imgs:
            in_idx = 3 + (1 if has_audio else 0) + si["idx"]
            next_label = f"sub{si['idx']}" if si["idx"] < len(_sub_imgs) - 1 else "final"
            filters.append(
                f"[{in_idx}:v]format=rgba[simg{si['idx']}];"
                f"[{current_label}][simg{si['idx']}]overlay=(W-w)/2:H-480"
                f":enable='between(t,{si['start']:.3f},{si['end']:.3f})'[{next_label}]"
            )
            current_label = next_label
    else:
        filters.append("[composited]null[final]")

    filter_complex = ";\n".join(filters)

    # 3. FFmpeg 명령어 빌드
    cmd = ["ffmpeg", "-y"]
    cmd.extend(["-i", video_path])            # input 0: 영상
    cmd.extend(["-i", title_img])             # input 1: 제목 이미지
    cmd.extend(["-i", bottom_img])            # input 2: 하단 이미지

    if has_audio:
        cmd.extend(["-i", audio_path])        # input 3: TTS 오디오

    # 자막 이미지 input 추가
    audio_idx = 3 if has_audio else -1
    for si in _sub_imgs:
        cmd.extend(["-i", si["path"]])

    cmd.extend(["-filter_complex", filter_complex])
    cmd.extend(["-map", "[final]"])

    if has_audio:
        cmd.extend(["-map", f"{audio_idx}:a"])  # TTS 오디오
    else:
        cmd.extend(["-map", "0:a?"])          # 원본 오디오 fallback

    cmd.extend([
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k",
        "-r", "30", "-t", "60",
        "-movflags", "+faststart",
        output_path,
    ])

    _write_progress(progress_file, "렌더링", 10)
    print(f"[FFMPEG] 렌더링 시작: {output_path}")

    try:
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        duration = _get_video_duration(video_path)
        stderr_lines = []

        for line in proc.stderr:
            stderr_lines.append(line)
            if "time=" in line:
                try:
                    t_str = line.split("time=")[1].split()[0]
                    parts = t_str.split(":")
                    secs = float(parts[0])*3600 + float(parts[1])*60 + float(parts[2])
                    pct = min(95, int(10 + secs / max(duration, 1) * 85))
                    _write_progress(progress_file, "렌더링", pct)
                except Exception:
                    pass

        proc.wait(timeout=timeout)

        if proc.returncode != 0:
            err = "".join(stderr_lines[-10:])
            print(f"[FFMPEG] 실패: {err[-500:]}")
            shutil.rmtree(tmp_dir, ignore_errors=True)
            return {"status": "error", "error": err[-500:]}

        # 임시 파일 정리
        shutil.rmtree(tmp_dir, ignore_errors=True)

        _write_progress(progress_file, "완료", 100)
        out_p = Path(output_path)
        if out_p.exists() and out_p.stat().st_size > 10_000:
            print(f"[FFMPEG] 완료: {output_path} ({out_p.stat().st_size} bytes)")
            return {"status": "ok", "file_path": output_path, "file_size": out_p.stat().st_size}
        else:
            return {"status": "error", "error": "렌더링 파일 미생성"}
    except subprocess.TimeoutExpired:
        proc.kill()
        return {"status": "error", "error": f"렌더링 타임아웃 ({timeout}초 초과)"}
    except Exception as e:
        return {"status": "error", "error": str(e)}


def export_capcut_package(video_id: str, video_path: str, audio_path: str,
                           title: str = "", script: str = "",
                           channel: str = "", subtitle_blur: bool = False) -> dict:
    """CapCut용 소재 패키지 생성 (영상 + 오디오 + SRT 자막 + 메타데이터)"""
    pkg_dir = CAPCUT_DIR / video_id
    pkg_dir.mkdir(parents=True, exist_ok=True)

    # 1. 영상 복사 (블러 적용 시 블러된 영상)
    src_video = video_path
    if subtitle_blur:
        blurred = apply_subtitle_blur(video_path)
        src_video = blurred
    dst_video = pkg_dir / f"{video_id}.mp4"
    if not dst_video.exists():
        shutil.copy2(src_video, dst_video)

    # 2. TTS 오디오 복사
    dst_audio = pkg_dir / f"{video_id}_narration.mp3"
    if audio_path and os.path.exists(audio_path) and not dst_audio.exists():
        shutil.copy2(audio_path, dst_audio)

    # 3. SRT 자막: 장면 편집에서 생성된 SRT 우선 사용, 없으면 간이 생성
    srt_path = pkg_dir / f"{video_id}.srt"
    subtitle_srt = Path("output/subtitles") / f"{video_id}.srt"
    if subtitle_srt.exists() and subtitle_srt.stat().st_size > 10:
        import shutil
        shutil.copy2(str(subtitle_srt), str(srt_path))
    elif script and not srt_path.exists():
        lines = [l.strip() for l in script.split("\n") if l.strip()]
        duration_per_line = 30.0 / max(len(lines), 1)
        srt_content = ""
        for i, line in enumerate(lines):
            start_s = i * duration_per_line
            end_s = (i + 1) * duration_per_line
            srt_content += f"{i+1}\n"
            srt_content += f"{_srt_time(start_s)} --> {_srt_time(end_s)}\n"
            srt_content += f"{line}\n\n"
        srt_path.write_text(srt_content, encoding="utf-8")

    # 4. 메타데이터 JSON
    meta_path = pkg_dir / "metadata.json"
    meta_path.write_text(json.dumps({
        "video_id": video_id,
        "title": title,
        "channel": channel,
        "script": script,
        "subtitle_blur": subtitle_blur,
        "files": {
            "video": str(dst_video),
            "audio": str(dst_audio) if dst_audio.exists() else None,
            "srt": str(srt_path) if srt_path.exists() else None,
        }
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "status": "ok",
        "package_dir": str(pkg_dir),
        "files": [str(f) for f in pkg_dir.iterdir()],
    }


def _srt_time(seconds: float) -> str:
    """초를 SRT 시간 형식으로 변환"""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


class RenderRequest(BaseModel):
    job_id:        str
    video_id:      str
    subtitle_blur: bool = False
    remove_text:   bool = False
    voice_id:      str  = "ko-KR-InJoonNeural"
    tts_rate:      str  = "+25%"
    top_title:     str  = ""                      # 상단 훅 제목
    title_style:   dict = {}                      # 제목 스타일 (프리셋 or 커스텀)

@app.post("/render")
async def api_render(req: RenderRequest, bg: BackgroundTasks):
    """FFmpeg 렌더링 트리거"""
    render_id = f"r_{req.video_id[:8]}"
    _render_jobs[render_id] = {"status": "rendering", "video_id": req.video_id}

    def _run_render():
        try:
            # 1. 영상 다운로드
            dl = download_single_video(req.video_id)
            if dl.status == "error":
                _render_jobs[render_id] = {
                    "status": "error", "video_id": req.video_id,
                    "error": f"영상 다운로드 실패: {dl.error}",
                }
                return

            # 2. 결과 JSON에서 메타데이터 읽기
            result_path = RESULTS_DIR / f"{req.job_id}.json"
            title, channel, script = "", "", ""
            if result_path.exists():
                data = json.loads(result_path.read_text())
                data["download"] = {
                    "status": dl.status, "file_path": dl.file_path,
                    "file_size": dl.file_size,
                }
                result_path.write_text(json.dumps(data, ensure_ascii=False, indent=2))
                vi = data.get("video_info", {})
                title = vi.get("title", "")
                channel = vi.get("channel_title", "")
                script = data.get("script", "")

            # 3. TTS 나레이션 생성 (선택된 음성으로)
            audio_path = str(MP3_OUTPUT_DIR / f"{req.video_id}.mp3")
            if script:
                print(f"[RENDER] TTS 생성: voice={req.voice_id}, rate={req.tts_rate}")
                progress_file_tts = str((PROGRESS_DIR / f"{render_id}_tts.json").resolve())
                try:
                    import edge_tts, asyncio
                    async def _gen_tts():
                        comm = edge_tts.Communicate(script, req.voice_id, rate=req.tts_rate)
                        MP3_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
                        await comm.save(audio_path)
                    asyncio.run(_gen_tts())
                    print(f"[RENDER] TTS 완료: {audio_path}")
                except Exception as e:
                    print(f"[RENDER] TTS 실패: {e}")
                    audio_path = ""
            elif not os.path.exists(audio_path):
                audio_path = ""

            # 3.5. 텍스트 제거 (옵션)
            render_video = dl.file_path
            if req.remove_text:
                print("[RENDER] 텍스트 제거 처리 중...")
                # 결과 JSON에서 text_regions 읽기
                text_regions = []
                if result_path.exists():
                    data2 = json.loads(result_path.read_text())
                    text_regions = data2.get("text_regions", [])
                if not text_regions:
                    # 분석 시 감지하지 못했으면 지금 감지
                    text_regions = detect_text_regions(dl.file_path, sample_count=3)
                if text_regions:
                    render_video = remove_text_from_video(dl.file_path, text_regions)
                    print(f"[RENDER] 텍스트 제거 완료: {len(text_regions)}개 영역")
                else:
                    print("[RENDER] 감지된 텍스트 없음 — 건너뜀")

            # 4. FFmpeg 렌더링
            progress_file = str((PROGRESS_DIR / f"{render_id}.json").resolve())
            out_path = str(RENDERED_DIR / f"{req.video_id}_shorts.mp4")

            # 상단 제목: top_title이 있으면 사용, 없으면 기존 title 사용
            render_title = req.top_title or title
            result = ffmpeg_render_shorts(
                video_path=render_video,
                audio_path=audio_path,
                output_path=out_path,
                title=render_title,
                channel=channel,
                subtitle_blur=req.subtitle_blur,
                progress_file=progress_file,
                video_id=req.video_id,
                title_style=req.title_style or {},
            )

            if result["status"] == "ok":
                _render_jobs[render_id] = {
                    "status": "done", "video_id": req.video_id,
                    "file_path": result["file_path"],
                    "file_size": result["file_size"],
                }
                # 5. CapCut 소재 패키지도 자동 생성
                try:
                    export_capcut_package(
                        video_id=req.video_id, video_path=dl.file_path,
                        audio_path=audio_path, title=title,
                        script=script, channel=channel,
                        subtitle_blur=req.subtitle_blur,
                    )
                    print(f"[CAPCUT] 소재 패키지 생성 완료: {req.video_id}")
                except Exception as e:
                    print(f"[CAPCUT] 소재 패키지 생성 실패: {e}")
            else:
                _render_jobs[render_id] = {
                    "status": "error", "video_id": req.video_id,
                    "error": result.get("error", "렌더링 실패"),
                }
        except Exception as e:
            _render_jobs[render_id] = {
                "status": "error", "video_id": req.video_id,
                "error": str(e),
            }

    bg.add_task(_run_render)
    return {"render_id": render_id, "video_id": req.video_id, "status": "rendering"}


@app.get("/render/status")
async def render_status(render_id: str = Query(...)):
    job = _render_jobs.get(render_id)
    if not job:
        return {"status": "not_found", "render_id": render_id}
    # 렌더링 중이면 진행률 파일 읽기
    if job.get("status") == "rendering":
        progress_file = PROGRESS_DIR / f"{render_id}.json"
        if progress_file.exists():
            try:
                prog = json.loads(progress_file.read_text())
                job["progress_stage"]   = prog.get("stage", "")
                job["progress_percent"] = prog.get("percent", 0)
            except Exception:
                pass
    return job


@app.get("/render/download/{video_id}")
async def render_download(video_id: str):
    """완성된 쇼츠 mp4 다운로드"""
    out_path = RENDERED_DIR / f"{video_id}_shorts.mp4"
    if not out_path.exists():
        raise HTTPException(404, f"렌더링 파일 없음: {video_id}_shorts.mp4")
    return FileResponse(
        path=str(out_path), media_type="video/mp4",
        filename=f"{video_id}_shorts.mp4",
    )


# ── /render/capcut-package ───────────────────────────────────
@app.get("/render/capcut-package/{video_id}")
async def capcut_package_download(video_id: str):
    """CapCut 소재 패키지 ZIP 다운로드"""
    pkg_dir = CAPCUT_DIR / video_id
    if not pkg_dir.exists():
        raise HTTPException(404, f"CapCut 패키지 없음: {video_id}")

    zip_path = Path(tempfile.mktemp(suffix=".zip"))
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in pkg_dir.iterdir():
            zf.write(f, f.name)

    return FileResponse(
        path=str(zip_path), media_type="application/zip",
        filename=f"{video_id}_capcut_package.zip",
    )


# ── /golden-channels ────────────────────────────────────────
@app.get("/golden-channels")
async def get_golden_channels():
    """황금채널 리스트 조회"""
    return {
        "total":       _golden_channels.get("total", 0),
        "handles":     _golden_channels.get("handles", []),
        "channel_ids": _golden_channels.get("channel_ids", []),
    }


# ═══════════════════════════════════════════════════════════════
# 장면 분석 + 대본 자동 매핑 + 세그먼트별 TTS
# ═══════════════════════════════════════════════════════════════

def _extract_scene_thumbnails(video_path: str, timestamps: list, output_dir: str) -> list:
    """FFmpeg로 특정 시간의 썸네일 추출"""
    os.makedirs(output_dir, exist_ok=True)
    paths = []
    for i, ts in enumerate(timestamps):
        out = f"{output_dir}/scene_{i:03d}.jpg"
        cmd = ["ffmpeg", "-y", "-ss", str(ts), "-i", video_path,
               "-frames:v", "1", "-q:v", "5", "-s", "320x568", out]
        subprocess.run(cmd, capture_output=True, timeout=10)
        paths.append(out if os.path.exists(out) else "")
    return paths

def _detect_scene_changes(video_path: str, threshold: float = 0.3) -> list:
    """FFmpeg scene detection으로 장면 전환 시점 추출"""
    cmd = [
        "ffmpeg", "-i", video_path,
        "-vf", f"select='gt(scene,{threshold})',showinfo",
        "-f", "null", "-"
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        import re
        times = []
        for line in r.stderr.split("\n"):
            m = re.search(r"pts_time:(\d+\.?\d*)", line)
            if m:
                t = float(m.group(1))
                if t > 0.3:
                    times.append(round(t, 2))
        return sorted(set(times))
    except Exception as e:
        print(f"[SCENE] 장면 감지 실패: {e}")
        return []

def analyze_scenes(video_path: str, transcription: dict = None) -> list:
    """
    영상의 장면을 초 단위 세그먼트로 분석
    우선순위: Whisper 음성 세그먼트 기반 → FFmpeg scene detection fallback
    """
    duration = _get_video_duration(video_path)
    trans_segs = transcription.get("segments", []) if transcription else []

    segments = []

    if trans_segs:
        # ─── 음성 전사 기반 장면 분할 (메인 로직) ───
        # Whisper 세그먼트 = 실제 대사/나레이션 단위
        print(f"[SCENE] 음성 전사 기반 분할: {len(trans_segs)}개 세그먼트")

        for i, ts in enumerate(trans_segs):
            start = round(ts.get("start", 0), 2)
            end = round(ts.get("end", 0), 2)
            text = ts.get("text", "").strip()
            dur = round(end - start, 2)

            if dur < 0.3 or not text:
                continue

            segments.append({
                "segment_id": f"seg_{len(segments):03d}",
                "index": len(segments),
                "start_time": start,
                "end_time": end,
                "duration": dur,
                "scene_summary": text,  # 원본 대사 = 장면 요약
                "emotion": "",
                "action": "",
                "existing_text": text,  # 원본 음성 텍스트
                "narration_hint": text,
                "subtitle_hint": "",
                "mapped_script": "",
                "edited_script": "",
            })
    else:
        # ─── FFmpeg scene detection fallback ───
        print("[SCENE] 음성 없음 — FFmpeg scene detection 사용")
        scene_times = _detect_scene_changes(video_path)
        if not scene_times or scene_times[0] > 0.5:
            scene_times.insert(0, 0.0)
        scene_times.append(round(duration, 2))

        merged = [scene_times[0]]
        for t in scene_times[1:]:
            if t - merged[-1] >= 1.0:
                merged.append(t)
        if merged[-1] < duration - 0.5:
            merged.append(round(duration, 2))

        for i in range(len(merged) - 1):
            start = merged[i]
            end = merged[i + 1]
            segments.append({
                "segment_id": f"seg_{i:03d}",
                "index": i,
                "start_time": round(start, 2),
                "end_time": round(end, 2),
                "duration": round(end - start, 2),
                "scene_summary": "",
                "emotion": "",
                "action": "",
                "existing_text": "",
                "narration_hint": "",
                "subtitle_hint": "",
                "mapped_script": "",
                "edited_script": "",
            })

    print(f"[SCENE] 최종 {len(segments)}개 세그먼트 생성")
    return segments

def auto_map_script(segments: list, script: str) -> list:
    """
    대본을 장면 세그먼트에 자동 매핑
    - 세그먼트 수 == 문장 수: 1:1 매핑
    - 세그먼트 > 문장: 시간 비율 기반 분배
    - 세그먼트 < 문장: 긴 세그먼트에 여러 문장 배치
    - 한국어 약 4.5자/초 기준으로 TTS 길이 예측
    """
    if not segments or not script:
        return segments

    import re
    # 문장 분리: 마침표/느낌표/물음표 기준, 또는 줄바꿈
    sentences = [s.strip() for s in re.split(r'(?<=[.!?。])\s+|\n+', script) if s.strip()]
    if not sentences:
        return segments

    result = [dict(s) for s in segments]
    n_seg = len(result)
    n_sent = len(sentences)

    if n_seg == 0:
        return result

    # 한국어 TTS 속도: 약 4.5자/초 (1.25배속 기준)
    CHARS_PER_SEC = 4.5

    if n_sent <= n_seg:
        # 문장 수 <= 세그먼트 수: 1:1 매핑 (남는 세그먼트는 비움)
        for i, sent in enumerate(sentences):
            result[i]["mapped_script"] = sent
            result[i]["edited_script"] = sent
        for i in range(n_sent, n_seg):
            result[i]["mapped_script"] = ""
            result[i]["edited_script"] = ""
    else:
        # 문장 수 > 세그먼트 수: 시간 비율 기반 분배
        total_dur = sum(s["duration"] for s in result) or 1.0
        sent_idx = 0

        for seg in result:
            if sent_idx >= n_sent:
                break

            # 이 세그먼트의 시간에 맞는 글자 수 예산
            char_budget = seg["duration"] * CHARS_PER_SEC
            assigned = []
            char_total = 0

            while sent_idx < n_sent:
                s_len = len(sentences[sent_idx])
                # 첫 문장은 무조건 배치, 이후는 예산 확인
                if assigned and (char_total + s_len) > char_budget * 1.3:
                    break
                assigned.append(sentences[sent_idx])
                char_total += s_len
                sent_idx += 1

            seg["mapped_script"] = " ".join(assigned)
            seg["edited_script"] = seg["mapped_script"]

        # 남은 문장 → 마지막 세그먼트
        if sent_idx < n_sent:
            remaining = " ".join(sentences[sent_idx:])
            if result:
                result[-1]["mapped_script"] += " " + remaining
                result[-1]["edited_script"] = result[-1]["mapped_script"]

    print(f"[MAP] {n_sent}문장 → {n_seg}세그먼트 매핑 완료")
    return result

# ── 장면 분석 API ──────────────────────────────────────────
class SceneAnalyzeRequest(BaseModel):
    job_id: str

@app.post("/scenes/analyze")
async def api_scene_analyze(req: SceneAnalyzeRequest, bg: BackgroundTasks):
    """STEP 2.5: 장면 분석 (scene detection + 세그먼트 생성)"""
    result = _job_results.get(req.job_id)
    if not result:
        path = RESULTS_DIR / f"{req.job_id}.json"
        if path.exists():
            result = json.loads(path.read_text())
    if not result:
        raise HTTPException(404, "분석 결과 없음")

    video_id = result["video_id"]
    dl = result.get("download") or {}
    video_path = dl.get("file_path", "")
    if not video_path or not os.path.exists(video_path):
        dl2 = download_single_video(video_id)
        video_path = dl2.file_path

    def _run():
        try:
            print(f"[SCENE] 장면 분석 시작: {video_id}")
            trans = result.get("transcription") or {}
            segments = analyze_scenes(video_path, trans)
            print(f"[SCENE] {len(segments)}개 세그먼트 생성")

            # 썸네일 추출
            thumb_dir = f"output/thumbnails/{video_id}"
            mid_times = [(s["start_time"] + s["end_time"]) / 2 for s in segments]
            thumbs = _extract_scene_thumbnails(video_path, mid_times, thumb_dir)
            for i, s in enumerate(segments):
                s["thumbnail"] = thumbs[i] if i < len(thumbs) else ""

            result["scene_segments"] = segments
            _job_results[req.job_id] = result
            (RESULTS_DIR / f"{req.job_id}.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=2))
            print(f"[SCENE] 완료")
        except Exception as e:
            print(f"[SCENE] 오류: {e}")
            traceback.print_exc()

    bg.add_task(_run)
    return {"status": "started", "job_id": req.job_id}

@app.get("/scenes/status")
async def scene_status(job_id: str = Query(...)):
    result = _job_results.get(job_id)
    if result and result.get("scene_segments"):
        return {"status": "done", "count": len(result["scene_segments"])}
    return {"status": "pending"}

@app.get("/scenes/{job_id}")
async def get_scenes(job_id: str):
    result = _job_results.get(job_id)
    if not result:
        path = RESULTS_DIR / f"{job_id}.json"
        if path.exists():
            result = json.loads(path.read_text())
    if not result or not result.get("scene_segments"):
        raise HTTPException(404, "장면 분석 결과 없음")
    return {"segments": result["scene_segments"], "video_id": result["video_id"]}

@app.get("/scenes/{job_id}/thumbnail/{seg_index}")
async def get_scene_thumbnail(job_id: str, seg_index: int):
    result = _job_results.get(job_id)
    if not result:
        path = RESULTS_DIR / f"{job_id}.json"
        if path.exists():
            result = json.loads(path.read_text())
    segs = (result or {}).get("scene_segments", [])
    if seg_index >= len(segs):
        raise HTTPException(404)
    thumb = segs[seg_index].get("thumbnail", "")
    if thumb and os.path.exists(thumb):
        return FileResponse(thumb, media_type="image/jpeg")
    raise HTTPException(404, "썸네일 없음")


# ── 대본 자동 매핑 API ─────────────────────────────────────
class ScriptMapRequest(BaseModel):
    job_id: str
    script: str

@app.post("/scenes/map-script")
async def api_map_script(req: ScriptMapRequest):
    """대본을 장면 세그먼트에 자동 매핑"""
    result = _job_results.get(req.job_id)
    if not result:
        path = RESULTS_DIR / f"{req.job_id}.json"
        if path.exists():
            result = json.loads(path.read_text())
    if not result or not result.get("scene_segments"):
        raise HTTPException(400, "먼저 장면 분석을 실행하세요")

    mapped = auto_map_script(result["scene_segments"], req.script)
    result["scene_segments"] = mapped
    result["script"] = req.script
    _job_results[req.job_id] = result
    (RESULTS_DIR / f"{req.job_id}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2))

    return {"status": "ok", "segments": mapped}


# ── 세그먼트 편집 API ──────────────────────────────────────
class SegmentEditRequest(BaseModel):
    job_id: str
    segments: list  # [{segment_id, edited_script}, ...]

@app.put("/scenes/edit")
async def api_edit_segments(req: SegmentEditRequest):
    """텍스트 편집기에서 수정된 세그먼트 저장"""
    result = _job_results.get(req.job_id)
    if not result:
        path = RESULTS_DIR / f"{req.job_id}.json"
        if path.exists():
            result = json.loads(path.read_text())
    if not result or not result.get("scene_segments"):
        raise HTTPException(400, "장면 데이터 없음")

    existing = {s["segment_id"]: s for s in result["scene_segments"]}
    for edit in req.segments:
        sid = edit.get("segment_id")
        if sid in existing:
            existing[sid]["edited_script"] = edit.get("edited_script", "")

    result["scene_segments"] = list(existing.values())
    _job_results[req.job_id] = result
    (RESULTS_DIR / f"{req.job_id}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2))
    return {"status": "ok"}


# ── 세그먼트별 TTS API ────────────────────────────────────
class SegmentTTSRequest(BaseModel):
    job_id:   str
    video_id: str
    voice_id: str = "ko-KR-InJoonNeural"
    rate:     str = "+25%"

@app.post("/scenes/tts")
async def api_segment_tts(req: SegmentTTSRequest, bg: BackgroundTasks):
    """세그먼트별 TTS mp3 생성"""
    result = _job_results.get(req.job_id)
    if not result or not result.get("scene_segments"):
        raise HTTPException(400, "장면 데이터 없음")

    segments = result["scene_segments"]
    video_id = req.video_id

    def _run():
        try:
            import asyncio
            seg_dir = MP3_OUTPUT_DIR / video_id / "segments"
            seg_dir.mkdir(parents=True, exist_ok=True)

            total_ok = 0
            for seg in segments:
                text = seg.get("edited_script") or seg.get("mapped_script", "")
                if not text.strip():
                    seg["tts_path"] = ""
                    seg["tts_duration"] = 0
                    continue

                out_path = str(seg_dir / f"{seg['segment_id']}.mp3")
                try:
                    asyncio.run(_tts_async(text, out_path, req.voice_id, rate=req.rate))
                    # mp3 길이 측정
                    dur = _get_video_duration(out_path)
                    seg["tts_path"] = out_path
                    seg["tts_duration"] = round(dur, 2)
                    total_ok += 1
                    print(f"  [TTS] {seg['segment_id']}: {dur:.1f}s")
                except Exception as e:
                    seg["tts_path"] = ""
                    seg["tts_duration"] = 0
                    seg["tts_error"] = str(e)

            # 전체 합치기
            combined_path = str(MP3_OUTPUT_DIR / f"{video_id}.mp3")
            seg_files = [s["tts_path"] for s in segments if s.get("tts_path")]
            if seg_files:
                concat_list = str(seg_dir / "concat.txt")
                with open(concat_list, "w") as f:
                    for p in seg_files:
                        f.write(f"file '{p}'\n")
                cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0",
                       "-i", concat_list, "-c", "copy", combined_path]
                subprocess.run(cmd, capture_output=True, timeout=30)

            result["scene_segments"] = segments
            result["tts_result"] = {
                "status": "ok", "total_segments": len(segments),
                "generated": total_ok, "mp3_path": combined_path,
            }
            _job_results[req.job_id] = result
            (RESULTS_DIR / f"{req.job_id}.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=2))
            print(f"[SEGMENT TTS] 완료: {total_ok}/{len(segments)}")
        except Exception as e:
            print(f"[SEGMENT TTS] 오류: {e}")
            traceback.print_exc()

    bg.add_task(_run)
    return {"status": "started"}


# ── /title/presets ──────────────────────────────────────────
@app.get("/title/presets")
async def get_title_presets():
    """상단 제목 스타일 프리셋 목록"""
    return {"presets": {k: {**v, "id": k} for k, v in TITLE_PRESETS.items()}}

class TitlePreviewRequest(BaseModel):
    text:  str = "첫 번째 줄 제목\n두 번째 줄 제목"
    style: dict = {}

@app.post("/title/preview")
async def title_preview(req: TitlePreviewRequest):
    """제목 이미지 미리보기 생성 → base64 PNG 반환"""
    import base64
    tmp = tempfile.mktemp(suffix=".png")
    _generate_title_image(req.text, output_path=tmp, style=req.style)
    with open(tmp, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    os.remove(tmp)
    return {"image": f"data:image/png;base64,{b64}"}

class TitleSuggestRequest(BaseModel):
    job_id: str
    mode:   str = "hook"  # hook | summary | emotional | twist

@app.post("/title/suggest")
async def title_suggest(req: TitleSuggestRequest):
    """분석 결과 기반 상단 제목 자동 추천"""
    result = _job_results.get(req.job_id)
    if not result:
        path = RESULTS_DIR / f"{req.job_id}.json"
        if path.exists():
            result = json.loads(path.read_text())
    if not result:
        raise HTTPException(404, "분석 결과를 찾을 수 없습니다")

    vi = result.get("video_info", {})
    title = vi.get("title", "")
    trans = result.get("transcription", {})
    trans_text = trans.get("text", "")[:200] if trans else ""
    script = result.get("script", "")[:200]

    suggestions = []
    # 기본: 원본 제목에서 훅 생성
    words = title.split()
    if len(title) > 20:
        mid = len(title) // 2
        # 자연스러운 줄바꿈 위치 찾기
        break_pos = title.rfind(" ", 0, mid + 5)
        if break_pos < 5:
            break_pos = mid
        l1 = title[:break_pos].strip()
        l2 = title[break_pos:].strip()
        suggestions.append({"text": f"{l1}\n{l2}", "mode": "summary", "label": "제목 분할"})
    else:
        suggestions.append({"text": title, "mode": "summary", "label": "원본 제목"})

    # 호기심 유발 훅
    if trans_text:
        hook = trans_text[:30].strip()
        if hook:
            suggestions.append({"text": f"이거 실화임?\n{hook}...", "mode": "hook", "label": "호기심 훅"})
    if script:
        first_line = script.split(".")[0][:25].strip()
        if first_line:
            suggestions.append({"text": f"충격적인 순간\n{first_line}", "mode": "emotional", "label": "감정 훅"})

    # 반전 훅
    suggestions.append({"text": f"아무도 몰랐던 사실\n{title[:20]}의 진실", "mode": "twist", "label": "반전 훅"})

    return {"suggestions": suggestions}


# ── /health ──────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {
        "status":             "ok",
        "version":            "9.0.0",
        "api_key_configured": bool(YOUTUBE_API_KEY),
        "yt_dlp_installed":   _check_ytdlp(),
        "ffmpeg_installed":   _check_ffmpeg(),
        "openai_configured":  bool(OPENAI_API_KEY),
        "golden_channels":    _golden_channels.get("total", 0),
    }


# ── /dashboard ───────────────────────────────────────────────
@app.get("/")
async def dashboard():
    """대시보드 HTML 서빙"""
    html_path = Path(__file__).parent / "dashboard.html"
    if not html_path.exists():
        raise HTTPException(404, "dashboard.html 없음")
    from fastapi.responses import HTMLResponse
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))