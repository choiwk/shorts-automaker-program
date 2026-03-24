"""
Audio Editor Router — 파형 생성, 타이밍 조정, 자동 정렬
"""
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from typing import List, Optional
import subprocess, json, os, tempfile
from pathlib import Path

from ..models.project import Project
from .project import _load, _save
from ..config import PROJECTS_DIR, MP3_OUTPUT_DIR

router = APIRouter(prefix="/api/v1/projects/{pid}/audio", tags=["Audio"])


@router.get("/waveform")
async def get_waveform(pid: str, samples: int = 800):
    """오디오 파형 피크 데이터 (JSON 배열)"""
    p = _load(pid)

    # 프로젝트의 오디오 파일 찾기
    audio_path = _find_audio(p)
    if not audio_path:
        raise HTTPException(404, "오디오 파일 없음. TTS를 먼저 생성하세요.")

    # FFmpeg로 파형 추출
    try:
        cmd = [
            "ffmpeg", "-i", audio_path, "-ac", "1", "-f", "s16le",
            "-acodec", "pcm_s16le", "-ar", "8000", "pipe:1"
        ]
        result = subprocess.run(cmd, capture_output=True, timeout=30)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.decode()[-200:])

        import struct
        raw = result.stdout
        total_samples = len(raw) // 2
        step = max(1, total_samples // samples)

        peaks = []
        for i in range(0, total_samples, step):
            if i * 2 + 2 > len(raw):
                break
            val = struct.unpack_from('<h', raw, i * 2)[0]
            peaks.append(round(abs(val) / 32768.0, 3))

        # duration 계산
        duration = total_samples / 8000.0

        return {
            "peaks": peaks[:samples],
            "duration": round(duration, 2),
            "sample_rate": 8000,
            "audio_path": audio_path,
        }
    except Exception as e:
        raise HTTPException(500, f"파형 생성 실패: {e}")


@router.get("/combined")
async def get_combined_audio(pid: str):
    """결합된 오디오 스트리밍"""
    p = _load(pid)
    audio_path = _find_audio(p)
    if not audio_path or not os.path.exists(audio_path):
        raise HTTPException(404, "오디오 파일 없음")
    return FileResponse(audio_path, media_type="audio/mpeg")


class TimingUpdate(BaseModel):
    sentence_id: str
    start_time: float
    end_time: float

@router.put("/timing")
async def update_timing(pid: str, updates: List[TimingUpdate]):
    """자막/문장 타이밍 수동 조정"""
    p = _load(pid)
    updated = 0
    for upd in updates:
        for ch in p.script.chapters:
            for s in ch.sentences:
                if s.id == upd.sentence_id:
                    s.start_time = upd.start_time
                    s.end_time = upd.end_time
                    updated += 1
    if updated == 0:
        raise HTTPException(404, "수정할 문장 없음")
    p.touch()
    _save(p)
    return {"status": "ok", "updated": updated}


@router.post("/auto-align")
async def auto_align(pid: str):
    """문장 타이밍 자동 정렬 (문장 길이 비례 배분)"""
    p = _load(pid)
    audio_path = _find_audio(p)
    if not audio_path:
        raise HTTPException(404, "오디오 파일 없음")

    # 전체 오디오 길이
    duration = _get_duration(audio_path)
    if duration <= 0:
        raise HTTPException(500, "오디오 길이 측정 실패")

    # 모든 문장 수집
    all_sentences = []
    for ch in p.script.chapters:
        all_sentences.extend(ch.sentences)

    if not all_sentences:
        raise HTTPException(400, "문장 없음")

    # 글자 수 비례 배분
    total_chars = sum(max(len(s.text), 1) for s in all_sentences)
    current_time = 0.0

    for s in all_sentences:
        char_ratio = max(len(s.text), 1) / total_chars
        seg_duration = duration * char_ratio
        s.start_time = round(current_time, 2)
        s.end_time = round(current_time + seg_duration, 2)
        current_time += seg_duration

    p.touch()
    _save(p)

    return {
        "status": "ok",
        "duration": duration,
        "sentences": [{"id": s.id, "text": s.text, "start": s.start_time, "end": s.end_time}
                      for s in all_sentences]
    }


@router.post("/fit-to-audio")
async def fit_scenes_to_audio(pid: str):
    """씬 길이를 오디오 타이밍에 맞게 조정"""
    p = _load(pid)

    # 먼저 auto-align 실행
    audio_path = _find_audio(p)
    if not audio_path:
        raise HTTPException(404, "오디오 없음")

    duration = _get_duration(audio_path)

    # 문장 타이밍이 없으면 자동 정렬
    all_sentences = []
    for ch in p.script.chapters:
        all_sentences.extend(ch.sentences)

    if all_sentences and all_sentences[0].end_time == 0:
        total_chars = sum(max(len(s.text), 1) for s in all_sentences)
        current = 0.0
        for s in all_sentences:
            seg = duration * max(len(s.text), 1) / total_chars
            s.start_time = round(current, 2)
            s.end_time = round(current + seg, 2)
            current += seg

    # 씬이 없으면 문장별로 자동 생성
    if not p.scenes:
        from ..models.project import Scene
        for i, s in enumerate(all_sentences):
            p.scenes.append(Scene(
                order=i,
                sentence_ids=[s.id],
                duration=round(s.end_time - s.start_time, 2),
                duration_mode="fit_to_audio",
            ))
    else:
        # 기존 씬의 길이를 연결된 문장 타이밍에 맞춤
        sid_map = {s.id: s for s in all_sentences}
        for scene in p.scenes:
            if scene.sentence_ids:
                starts = [sid_map[sid].start_time for sid in scene.sentence_ids if sid in sid_map]
                ends = [sid_map[sid].end_time for sid in scene.sentence_ids if sid in sid_map]
                if starts and ends:
                    scene.duration = round(max(ends) - min(starts), 2)

    p.touch()
    _save(p)
    return {"status": "ok", "scenes": len(p.scenes), "duration": duration}


def _find_audio(p: Project) -> Optional[str]:
    """프로젝트의 오디오 파일 경로 탐색"""
    # 1. 프로젝트 내 문장별 오디오
    for ch in p.script.chapters:
        for s in ch.sentences:
            if s.tts_audio_file and os.path.exists(s.tts_audio_file):
                return s.tts_audio_file

    # 2. video_id 기반 mp3
    vid = p.source.video_id
    if vid:
        mp3 = MP3_OUTPUT_DIR / f"{vid}.mp3"
        if mp3.exists():
            return str(mp3)

    return None


def _get_duration(audio_path: str) -> float:
    try:
        cmd = ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
               "-of", "json", audio_path]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        data = json.loads(r.stdout)
        return float(data.get("format", {}).get("duration", 0))
    except Exception:
        return 0.0
