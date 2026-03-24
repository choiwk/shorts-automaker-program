"""
upload_api.py — YouTube Data API v3 업로드 모듈
pip install google-api-python-client google-auth-httplib2 google-auth-oauthlib
"""
import os, json, time, pickle
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional

try:
    from google.oauth2.credentials      import Credentials
    from google.auth.transport.requests import Request
    from google_auth_oauthlib.flow      import InstalledAppFlow
    from googleapiclient.discovery      import build
    from googleapiclient.http           import MediaFileUpload
    from googleapiclient.errors         import HttpError
    GOOGLE_LIBS_OK = True
except ImportError:
    GOOGLE_LIBS_OK = False

SCOPES           = ["https://www.googleapis.com/auth/youtube.upload"]
TOKEN_PATH       = Path(".youtube_token.pickle")
CREDENTIALS_PATH = Path("client_secrets.json")

@dataclass
class UploadMeta:
    video_path:  str
    title:       str
    description: str  = ""
    tags:        list = field(default_factory=list)
    category_id: str  = "22"
    privacy:     str  = "public"
    language:    str  = "ko"

@dataclass
class UploadResult:
    video_id:    str
    status:      str
    youtube_url: str = ""
    error:       str = ""

def _get_credentials():
    creds = None
    if TOKEN_PATH.exists():
        with open(TOKEN_PATH, "rb") as f:
            creds = pickle.load(f)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    elif not creds or not creds.valid:
        if not CREDENTIALS_PATH.exists():
            raise FileNotFoundError(
                "client_secrets.json 없음\n"
                "Google Cloud Console → 사용자 인증 정보 → OAuth 2.0 클라이언트 ID\n"
                "→ 데스크톱 앱 → JSON 다운로드 → client_secrets.json 으로 저장"
            )
        flow  = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_PATH), SCOPES)
        creds = flow.run_local_server(port=0)
    with open(TOKEN_PATH, "wb") as f:
        pickle.dump(creds, f)
    return creds

def _build_client():
    if not GOOGLE_LIBS_OK:
        raise RuntimeError("pip install google-api-python-client google-auth-httplib2 google-auth-oauthlib")
    return build("youtube", "v3", credentials=_get_credentials())

def _shorts_desc(desc, tags):
    hashtags = ["#Shorts", "#Short", "#YouTubeShorts"] + [f"#{t.replace(' ','')}" for t in tags[:5]]
    return (desc.strip() + "\n\n" if desc.strip() else "") + " ".join(hashtags)

def upload_video(meta: UploadMeta, retry: int = 3) -> UploadResult:
    if not Path(meta.video_path).exists():
        return UploadResult("", "error", error=f"파일 없음: {meta.video_path}")

    print(f"\n[UPLOAD API] {meta.title[:50]}")
    try:
        youtube = _build_client()
    except Exception as e:
        return UploadResult("", "error", error=str(e))

    body    = {"snippet": {"title": meta.title[:100], "description": _shorts_desc(meta.description, meta.tags),
                           "tags": meta.tags, "categoryId": meta.category_id,
                           "defaultLanguage": meta.language},
               "status":  {"privacyStatus": meta.privacy, "selfDeclaredMadeForKids": False}}
    media   = MediaFileUpload(meta.video_path, mimetype="video/mp4", resumable=True, chunksize=256*1024)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    for attempt in range(1, retry + 1):
        try:
            response = None
            while response is None:
                status_obj, response = request.next_chunk()
                if status_obj:
                    print(f"\r  업로드: {int(status_obj.progress()*100)}%", end="", flush=True)
            print()
            vid = response["id"]
            url = f"https://www.youtube.com/shorts/{vid}"
            print(f"  ✅ {url}")
            return UploadResult(vid, "ok", youtube_url=url)
        except HttpError as e:
            reason = json.loads(e.content.decode()).get("error",{}).get("errors",[{}])[0].get("reason","")
            if e.resp.status == 403 and reason == "quotaExceeded":
                return UploadResult("", "quota_exceeded", error="할당량 초과")
            if attempt < retry and e.resp.status in (500,502,503,504):
                time.sleep(2**attempt); continue
            return UploadResult("", "error", error=str(e))
        except Exception as e:
            if attempt < retry: time.sleep(2**attempt); continue
            return UploadResult("", "error", error=str(e))
    return UploadResult("", "error", error="최대 재시도 초과")

def batch_upload(items: list, delay_sec: int = 10) -> list:
    results = []
    print(f"\n{'='*50}\n[BATCH UPLOAD] {len(items)}개\n{'='*50}")
    for i, meta in enumerate(items):
        print(f"\n[{i+1}/{len(items)}]")
        r = upload_video(meta)
        results.append({"title": meta.title, "video_path": meta.video_path,
                         "status": r.status, "video_id": r.video_id,
                         "youtube_url": r.youtube_url, "error": r.error})
        if r.status == "quota_exceeded": break
        if i < len(items) - 1: time.sleep(delay_sec)
    ok   = sum(1 for r in results if r["status"] == "ok")
    fail = sum(1 for r in results if r["status"] != "ok")
    print(f"\n[DONE] ✅ {ok} | ❌ {fail}")
    return results
