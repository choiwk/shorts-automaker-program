"""
Script Editor Router — 대본 편집, 문장 분할/병합, 자막 생성
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import List, Optional
import json, uuid
from datetime import datetime

from ..models.project import Project, Chapter, Sentence
from .project import _load, _save

router = APIRouter(prefix="/api/v1/projects/{pid}/script", tags=["Script"])


class SentenceUpdate(BaseModel):
    text: str

class SplitRequest(BaseModel):
    position: int  # 분할 위치 (글자 인덱스)

class MergeRequest(BaseModel):
    sentence_ids: List[str]

class RegenerateRequest(BaseModel):
    mode: str = "subtitle"  # subtitle | audio | both


@router.get("")
async def get_script(pid: str):
    p = _load(pid)
    return p.script.model_dump()


@router.put("")
async def update_full_script(pid: str, data: dict):
    """전체 대본 교체 (텍스트 → 자동 문장 분리)"""
    p = _load(pid)
    text = data.get("text", "")
    if not text:
        raise HTTPException(400, "text 필드 필요")

    # 히스토리 저장
    p.script.edit_history.append({
        "timestamp": datetime.now().isoformat(),
        "action": "replace_all",
        "before_chapters": len(p.script.chapters),
    })

    # 텍스트를 문장 단위로 분리
    sentences = []
    for line in text.strip().split("\n"):
        line = line.strip()
        if line:
            sentences.append(Sentence(text=line))

    p.script.chapters = [Chapter(title="Chapter 1", sentences=sentences)]
    p.touch()
    _save(p)
    return p.script.model_dump()


@router.put("/sentences/{sid}")
async def update_sentence(pid: str, sid: str, req: SentenceUpdate):
    """개별 문장 수정"""
    p = _load(pid)
    for ch in p.script.chapters:
        for s in ch.sentences:
            if s.id == sid:
                old_text = s.text
                s.text = req.text
                s.tts_audio_file = None  # 오디오 무효화
                p.script.edit_history.append({
                    "timestamp": datetime.now().isoformat(),
                    "action": "edit_sentence",
                    "target_id": sid,
                    "before": old_text,
                    "after": req.text,
                })
                p.touch()
                _save(p)
                return {"status": "ok", "sentence": s.model_dump()}
    raise HTTPException(404, f"문장 {sid} 없음")


@router.post("/sentences/{sid}/split")
async def split_sentence(pid: str, sid: str, req: SplitRequest):
    """문장 분할"""
    p = _load(pid)
    for ch in p.script.chapters:
        for i, s in enumerate(ch.sentences):
            if s.id == sid:
                if req.position <= 0 or req.position >= len(s.text):
                    raise HTTPException(400, "분할 위치 범위 밖")

                part1 = s.text[:req.position].strip()
                part2 = s.text[req.position:].strip()

                s1 = Sentence(text=part1)
                s2 = Sentence(text=part2)

                ch.sentences[i:i+1] = [s1, s2]

                p.script.edit_history.append({
                    "timestamp": datetime.now().isoformat(),
                    "action": "split_sentence",
                    "target_id": sid,
                    "result_ids": [s1.id, s2.id],
                })
                p.touch()
                _save(p)
                return {"status": "ok", "new_sentences": [s1.model_dump(), s2.model_dump()]}
    raise HTTPException(404, f"문장 {sid} 없음")


@router.post("/sentences/merge")
async def merge_sentences(pid: str, req: MergeRequest):
    """인접 문장 병합"""
    if len(req.sentence_ids) < 2:
        raise HTTPException(400, "2개 이상 문장 필요")

    p = _load(pid)
    for ch in p.script.chapters:
        ids_in_ch = [s.id for s in ch.sentences]
        if all(sid in ids_in_ch for sid in req.sentence_ids):
            # 인접 확인
            indices = sorted([ids_in_ch.index(sid) for sid in req.sentence_ids])
            if indices != list(range(indices[0], indices[0]+len(indices))):
                raise HTTPException(400, "인접하지 않은 문장은 병합 불가")

            merged_text = " ".join(ch.sentences[i].text for i in indices)
            new_s = Sentence(text=merged_text)

            ch.sentences[indices[0]:indices[-1]+1] = [new_s]

            p.script.edit_history.append({
                "timestamp": datetime.now().isoformat(),
                "action": "merge_sentences",
                "source_ids": req.sentence_ids,
                "result_id": new_s.id,
            })
            p.touch()
            _save(p)
            return {"status": "ok", "merged": new_s.model_dump()}

    raise HTTPException(404, "해당 문장을 찾을 수 없음")


@router.delete("/sentences/{sid}")
async def delete_sentence(pid: str, sid: str):
    p = _load(pid)
    for ch in p.script.chapters:
        for i, s in enumerate(ch.sentences):
            if s.id == sid:
                ch.sentences.pop(i)
                p.script.edit_history.append({
                    "timestamp": datetime.now().isoformat(),
                    "action": "delete_sentence",
                    "target_id": sid,
                })
                p.touch()
                _save(p)
                return {"status": "ok"}
    raise HTTPException(404, f"문장 {sid} 없음")


@router.get("/history")
async def get_history(pid: str):
    p = _load(pid)
    return {"history": p.script.edit_history}


@router.post("/undo")
async def undo_last(pid: str):
    """마지막 편집 취소 (히스토리 기반)"""
    p = _load(pid)
    if not p.script.edit_history:
        raise HTTPException(400, "취소할 편집 없음")
    last = p.script.edit_history.pop()
    p.touch()
    _save(p)
    return {"status": "ok", "undone": last}


@router.post("/from-text")
async def create_from_text(pid: str, data: dict):
    """자유 텍스트를 스마트하게 문장 분리"""
    text = data.get("text", "")
    rule = data.get("rule", "line")  # line | sentence | short

    p = _load(pid)
    sentences = []

    if rule == "line":
        # 줄바꿈 기준
        for line in text.strip().split("\n"):
            line = line.strip()
            if line:
                sentences.append(Sentence(text=line))
    elif rule == "sentence":
        # 문장 부호 기준
        import re
        parts = re.split(r'(?<=[.!?。？！])\s+', text.strip())
        for part in parts:
            part = part.strip()
            if part:
                sentences.append(Sentence(text=part))
    elif rule == "short":
        # 15자 이하 짧은 문장 우선
        for line in text.strip().split("\n"):
            line = line.strip()
            if not line:
                continue
            if len(line) <= 15:
                sentences.append(Sentence(text=line))
            else:
                # 쉼표나 조사에서 분할
                import re
                parts = re.split(r'(?<=,)\s*|(?<=\.)(?=\s)', line)
                for part in parts:
                    part = part.strip()
                    if part:
                        sentences.append(Sentence(text=part))

    p.script.chapters = [Chapter(title="Chapter 1", sentences=sentences)]
    p.touch()
    _save(p)
    return {"status": "ok", "sentence_count": len(sentences), "script": p.script.model_dump()}
