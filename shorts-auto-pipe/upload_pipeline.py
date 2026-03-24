"""
upload_pipeline.py — Remotion 렌더링 결과 → YouTube 업로드
사용법:
  python3 upload_pipeline.py                        # API 방식
  python3 upload_pipeline.py --method browser       # 브라우저 방식
  python3 upload_pipeline.py --privacy private      # 비공개 테스트
  python3 upload_pipeline.py --limit 3              # 최대 3개
  python3 upload_pipeline.py --login                # 브라우저 로그인 세션 저장
"""
import sys, json, argparse
from pathlib import Path
from datetime import datetime

from upload_api     import upload_video,         UploadMeta,        batch_upload
from upload_browser import upload_video_browser, BrowserUploadMeta, batch_upload_browser, save_login_session

# ── 경로 설정 (실제 폴더명에 맞게 자동 탐색) ──────────────────
BASE_DIR = Path(__file__).parent

def _find_dir(candidates):
    """후보 폴더명 목록에서 실제 존재하는 것 반환"""
    for name in candidates:
        p = BASE_DIR.parent / name
        if p.exists(): return p
    # 못 찾으면 첫 번째 후보 반환 (에러 메시지용)
    return BASE_DIR.parent / candidates[0]

PIPELINE_DIR = _find_dir(["shorts-auto-pipe", "shorts-auto-pipeline"])
REMOTION_DIR = _find_dir(["remotion-shorts", "remotion"])
RESULTS_DIR  = PIPELINE_DIR / "output/results"
RENDERED_DIR = REMOTION_DIR / "output/rendered"
UPLOAD_LOG   = BASE_DIR / "upload_log.json"

def _load_log():
    return json.loads(UPLOAD_LOG.read_text()) if UPLOAD_LOG.exists() else {}

def _save_log(log):
    UPLOAD_LOG.write_text(json.dumps(log, ensure_ascii=False, indent=2))

def _already_uploaded(video_id):
    return _load_log().get(video_id, {}).get("status") == "ok"

def _record(video_id, result):
    log = _load_log()
    log[video_id] = {**result, "uploaded_at": datetime.now().isoformat()}
    _save_log(log)

def _find_latest_result():
    if not RESULTS_DIR.exists():
        raise FileNotFoundError(
            f"결과 폴더 없음: {RESULTS_DIR}\n"
            f"1. shorts-auto-pipe 폴더에서 uvicorn main:app --port 8000 실행\n"
            f"2. POST http://localhost:8000/pipeline/run 으로 파이프라인 실행"
        )
    files = sorted(RESULTS_DIR.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
    if not files: raise FileNotFoundError("파이프라인 결과 JSON 없음")
    return files[0]

def _build_items(result_path, limit, privacy):
    data    = json.loads(result_path.read_text())
    tts_map = {t["video_id"]: t for t in data.get("tts_results", [])}
    items   = []

    for entry in data.get("safe_videos", [])[:limit]:
        v        = entry["video"]
        video_id = v["video_id"]

        if _already_uploaded(video_id):
            print(f"  ⏭️  이미 업로드됨: {v['title'][:40]}"); continue

        rendered = RENDERED_DIR / f"{video_id}_shorts.mp4"
        if not rendered.exists():
            print(f"  ⚠️  렌더링 파일 없음: {rendered.name} — 스킵"); continue

        tts  = tts_map.get(video_id, {})
        desc = tts.get("script", v.get("description",""))[:400]
        tags = ["Shorts","funny","viral","trending"] + [w.strip(".,!?") for w in v["title"].split() if len(w)>=3][:5]

        items.append({
            "video_id":   video_id,
            "video_path": str(rendered),
            "title":      v["title"][:100],
            "description": desc,
            "tags":        list(dict.fromkeys(tags))[:20],
            "privacy":     privacy,
        })
    return items

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--method",  choices=["api","browser"], default="api")
    parser.add_argument("--job",     help="파이프라인 job_id")
    parser.add_argument("--limit",   type=int, default=5)
    parser.add_argument("--privacy", choices=["public","private","unlisted"], default="public")
    parser.add_argument("--login",   action="store_true")
    args = parser.parse_args()

    # 브라우저 로그인 세션 저장
    if args.login:
        import asyncio; asyncio.run(save_login_session()); return

    print(f"\n파이프라인 폴더: {PIPELINE_DIR}")
    print(f"렌더링 폴더:     {RENDERED_DIR}")

    result_path = RESULTS_DIR / f"{args.job}.json" if args.job else _find_latest_result()
    print(f"결과 파일:       {result_path.name}")

    items = _build_items(result_path, args.limit, args.privacy)
    if not items:
        print("\n업로드할 영상 없음")
        print(f"  렌더링 폴더 확인: {RENDERED_DIR}"); return

    print(f"\n{'='*50}")
    print(f"[UPLOAD] 방식:{args.method.upper()} | {len(items)}개 | {args.privacy}")
    print(f"{'='*50}")
    for item in items: print(f"  • {item['title'][:50]}")

    if args.method == "api":
        metas   = [UploadMeta(**{k:v for k,v in item.items() if k!="video_id"}) for item in items]
        raw     = batch_upload(metas)
        results = [{"video_id": items[i]["video_id"], **r} for i,r in enumerate(raw)]
    else:
        metas   = [BrowserUploadMeta(**{k:v for k,v in item.items() if k!="video_id"}) for item in items]
        raw     = batch_upload_browser(metas)
        results = [{"video_id": items[i]["video_id"], **r} for i,r in enumerate(raw)]

    for r in results: _record(r["video_id"], r)

    print(f"\n{'='*50}")
    for r in results:
        icon = "✅" if r.get("status")=="ok" else "❌"
        print(f"  {icon} {r.get('title','')[:40]} {r.get('youtube_url','') or r.get('error','')[:50]}")
    print(f"\n로그: {UPLOAD_LOG}\n{'='*50}")

if __name__ == "__main__":
    main()
