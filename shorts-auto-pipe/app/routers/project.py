"""
Project CRUD Router — 프로젝트 생성/조회/수정/삭제
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
import json

from ..models.project import Project
from ..config import PROJECTS_DIR

router = APIRouter(prefix="/api/v1/projects", tags=["Projects"])


def _project_path(pid: str):
    return PROJECTS_DIR / pid / "project.json"

def _save(p: Project):
    d = PROJECTS_DIR / p.id
    d.mkdir(parents=True, exist_ok=True)
    (d / "project.json").write_text(p.model_dump_json(indent=2))

def _load(pid: str) -> Project:
    path = _project_path(pid)
    if not path.exists():
        raise HTTPException(404, f"프로젝트 {pid} 없음")
    return Project.model_validate_json(path.read_text())


@router.post("")
async def create_project(name: str = "새 프로젝트"):
    p = Project(name=name)
    _save(p)
    return p.model_dump()

@router.get("")
async def list_projects():
    projects = []
    if PROJECTS_DIR.exists():
        for d in sorted(PROJECTS_DIR.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
            pf = d / "project.json"
            if pf.exists():
                try:
                    p = Project.model_validate_json(pf.read_text())
                    projects.append({"id": p.id, "name": p.name,
                                     "updated_at": p.updated_at,
                                     "source_url": p.source.url})
                except Exception:
                    pass
    return {"projects": projects}

@router.get("/{pid}")
async def get_project(pid: str):
    return _load(pid).model_dump()

@router.put("/{pid}")
async def update_project(pid: str, data: dict):
    p = _load(pid)
    for k, v in data.items():
        if hasattr(p, k) and k not in ("id", "created_at"):
            setattr(p, k, v)
    p.touch()
    _save(p)
    return p.model_dump()

@router.delete("/{pid}")
async def delete_project(pid: str):
    import shutil
    d = PROJECTS_DIR / pid
    if d.exists():
        shutil.rmtree(d)
    return {"status": "deleted", "id": pid}

class ImportLegacyRequest(BaseModel):
    job_id: str

@router.post("/import-legacy")
async def import_from_legacy(req: ImportLegacyRequest):
    """기존 분석 결과를 프로젝트로 변환"""
    from ..config import RESULTS_DIR
    result_path = RESULTS_DIR / f"{req.job_id}.json"
    if not result_path.exists():
        raise HTTPException(404, f"분석 결과 {req.job_id} 없음")

    data = json.loads(result_path.read_text())
    vi = data.get("video_info", {})

    p = Project(
        name=vi.get("title", "Untitled")[:50],
        source={
            "url": f"https://youtube.com/shorts/{data.get('video_id', '')}",
            "video_id": data.get("video_id", ""),
            "title": vi.get("title", ""),
            "channel": vi.get("channel_title", ""),
            "copyright_status": data.get("copyright", {}).get("verdict", ""),
            "analysis": data.get("analysis", {}),
        }
    )

    # 대본이 있으면 문장 분리
    script_text = data.get("script", "")
    if script_text:
        from ..models.project import Chapter, Sentence
        sentences = []
        for line in script_text.strip().split("\n"):
            line = line.strip()
            if line:
                sentences.append(Sentence(text=line))
        p.script.chapters = [Chapter(title="Chapter 1", sentences=sentences)]

    _save(p)
    return {"status": "ok", "project": p.model_dump()}
