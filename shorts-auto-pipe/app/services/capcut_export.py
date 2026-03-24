"""
CapCut 프로젝트 자동 생성 — 로컬 CapCut 앱에 프로젝트 직접 생성
Mac: ~/Movies/CapCut/User Data/Projects/com.lveditor.draft/
"""
import json, os, shutil, uuid, time, subprocess, platform
from pathlib import Path
from datetime import datetime


CAPCUT_DRAFTS_MAC = Path.home() / "Movies" / "CapCut" / "User Data" / "Projects" / "com.lveditor.draft"
CAPCUT_DRAFTS_WIN = Path("C:/capcutproject/CapCut Drafts")


def get_capcut_drafts_dir() -> Path:
    """OS별 CapCut 프로젝트 폴더"""
    if platform.system() == "Darwin":
        return CAPCUT_DRAFTS_MAC
    return CAPCUT_DRAFTS_WIN


def is_capcut_installed() -> bool:
    if platform.system() == "Darwin":
        return Path("/Applications/CapCut.app").exists()
    # Windows: check common paths
    return any(Path(p).exists() for p in [
        "C:/Program Files/CapCut/CapCut.exe",
        os.path.expandvars("%LOCALAPPDATA%/CapCut/CapCut.exe"),
    ])


def create_capcut_project(
    project_name: str,
    video_path: str = None,
    audio_path: str = None,
    srt_content: str = None,
    width: int = 1080,
    height: int = 1920,
) -> dict:
    """
    CapCut 프로젝트 폴더를 직접 생성하여 CapCut 앱에서 바로 열 수 있게 함
    Returns: {"status", "draft_path", "draft_id"}
    """
    drafts_dir = get_capcut_drafts_dir()
    if not drafts_dir.exists():
        return {"status": "error", "error": f"CapCut 폴더 없음: {drafts_dir}"}

    # 프로젝트 폴더 생성
    safe_name = project_name.replace("/", "_").replace("\\", "_")[:50]
    draft_folder = drafts_dir / safe_name
    if draft_folder.exists():
        safe_name = f"{safe_name}_{int(time.time()) % 10000}"
        draft_folder = drafts_dir / safe_name

    draft_folder.mkdir(parents=True, exist_ok=True)
    resources_dir = draft_folder / "Resources"
    resources_dir.mkdir(exist_ok=True)

    draft_id = str(uuid.uuid4()).upper()
    now_ms = int(time.time() * 1000)

    # 에셋 복사
    video_resource = None
    audio_resource = None

    if video_path and os.path.exists(video_path):
        dst = resources_dir / os.path.basename(video_path)
        shutil.copy2(video_path, dst)
        video_resource = str(dst)

    if audio_path and os.path.exists(audio_path):
        dst = resources_dir / os.path.basename(audio_path)
        shutil.copy2(audio_path, dst)
        audio_resource = str(dst)

    # SRT 저장
    if srt_content:
        (draft_folder / "subtitles.srt").write_text(srt_content, encoding="utf-8")

    # draft_info.json 생성 (CapCut이 인식하는 최소 구조)
    draft_info = _build_draft_info(
        draft_id=draft_id,
        name=project_name,
        width=width,
        height=height,
        video_resource=video_resource,
        audio_resource=audio_resource,
    )
    (draft_folder / "draft_info.json").write_text(
        json.dumps(draft_info, ensure_ascii=False), encoding="utf-8")

    # draft_meta_info.json
    meta = {
        "cloud_draft_cover": False,
        "cloud_draft_sync": False,
        "cloud_package_completed_time": "",
        "draft_cloud_capcut_purchase_info": "",
        "draft_cloud_last_action_download": False,
        "draft_cloud_package_type": "",
        "draft_cloud_purchase_info": "",
        "draft_cloud_template_id": "",
        "draft_cloud_tutorial_info": "",
        "draft_cloud_videocut_purchase_info": "",
        "draft_cover": "draft_cover.jpg",
        "draft_deeplink_url": "",
        "draft_enterprise_info": {
            "draft_enterprise_extra": "",
            "draft_enterprise_id": "",
            "draft_enterprise_name": "",
            "enterprise_material": []
        },
        "draft_fold_path": str(draft_folder),
        "draft_id": draft_id,
        "draft_is_ai_shorts": False,
        "draft_is_invisible": False,
        "draft_json_file": str(draft_folder / "draft_info.json"),
        "draft_name": project_name,
        "draft_new_version": "",
        "draft_removable_storage_device": "",
        "draft_root_path": str(drafts_dir),
        "draft_segment_extra_info": None,
        "draft_timeline_materials_size": 0,
        "draft_type": "",
        "tm_draft_create": now_ms,
        "tm_draft_modified": now_ms,
        "tm_duration": 0,
    }
    (draft_folder / "draft_meta_info.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    # root_meta_info.json 업데이트 (CapCut 목록에 추가)
    _update_root_meta(drafts_dir, meta)

    return {
        "status": "ok",
        "draft_id": draft_id,
        "draft_path": str(draft_folder),
        "draft_name": safe_name,
        "resources": {
            "video": video_resource,
            "audio": audio_resource,
            "srt": str(draft_folder / "subtitles.srt") if srt_content else None,
        }
    }


def open_capcut():
    """CapCut 앱 실행"""
    if platform.system() == "Darwin":
        subprocess.Popen(["open", "-a", "CapCut"])
    elif platform.system() == "Windows":
        for p in ["C:/Program Files/CapCut/CapCut.exe",
                   os.path.expandvars("%LOCALAPPDATA%/CapCut/CapCut.exe")]:
            if os.path.exists(p):
                subprocess.Popen([p])
                return
    return True


def _build_draft_info(draft_id, name, width, height, video_resource, audio_resource):
    """CapCut draft_info.json 최소 구조"""
    return {
        "id": draft_id,
        "version": "360000",
        "new_version": "161.0.0",
        "name": name,
        "duration": 0,
        "create_time": int(time.time()),
        "update_time": int(time.time()),
        "fps": 30.0,
        "is_drop_frame_timecode": False,
        "color_space": -1,
        "config": {
            "video_mute": False,
            "record_audio_last_index": 1,
            "extract_audio_last_index": 1,
            "original_sound_last_index": 1,
        },
        "canvas_config": {
            "ratio": "original",
            "width": width,
            "height": height,
            "background": None,
        },
        "tracks": [],
        "group_container": None,
        "materials": {
            "flowers": [], "videos": [], "tail_leaders": [],
            "audios": [], "images": [], "texts": [],
            "effects": [], "transitions": [], "filters": [],
            "adjusts": [], "stickers": [],
        },
        "keyframes": {
            "videos": [], "audios": [], "texts": [],
            "stickers": [], "filters": [], "adjusts": [],
        },
        "keyframe_graph_list": [],
        "platform": {
            "os": "mac" if platform.system() == "Darwin" else "windows",
            "app_version": "8.2.0",
        },
        "relationships": [],
        "source": "default",
    }


def _update_root_meta(drafts_dir: Path, new_meta: dict):
    """root_meta_info.json에 새 프로젝트 추가"""
    root_meta_path = drafts_dir / "root_meta_info.json"
    try:
        if root_meta_path.exists():
            root = json.loads(root_meta_path.read_text())
        else:
            root = {"all_draft_store": []}

        # 중복 제거
        existing_ids = {d.get("draft_id") for d in root.get("all_draft_store", [])}
        if new_meta.get("draft_id") not in existing_ids:
            root["all_draft_store"].insert(0, new_meta)
            root_meta_path.write_text(json.dumps(root, ensure_ascii=False, indent=2))
    except Exception as e:
        print(f"[CapCut] root_meta 업데이트 실패: {e}")
