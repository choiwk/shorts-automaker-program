"""
upload_browser.py — Playwright 브라우저 자동화 업로드
pip install playwright && playwright install chromium
"""
import asyncio
from pathlib import Path
from dataclasses import dataclass

try:
    from playwright.async_api import async_playwright
    PLAYWRIGHT_OK = True
except ImportError:
    PLAYWRIGHT_OK = False

SESSION_PATH = Path(".youtube_session")
STUDIO_URL   = "https://studio.youtube.com"
TIMEOUT      = 60_000

@dataclass
class BrowserUploadMeta:
    video_path:    str
    title:         str
    description:   str  = ""
    tags:          list = None
    privacy:       str  = "public"
    made_for_kids: bool = False
    def __post_init__(self):
        if self.tags is None: self.tags = []

@dataclass
class BrowserUploadResult:
    title:       str
    status:      str
    youtube_url: str = ""
    error:       str = ""

async def save_login_session():
    if not PLAYWRIGHT_OK:
        print("pip install playwright && playwright install chromium"); return
    print("\n브라우저가 열립니다. Google 로그인 후 YouTube Studio가 보이면 Enter 키를 누르세요.")
    async with async_playwright() as p:
        SESSION_PATH.mkdir(exist_ok=True)
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context(viewport={"width":1280,"height":900})
        page    = await context.new_page()
        await page.goto("https://accounts.google.com")
        input("로그인 완료 후 Enter ▶ ")
        await context.storage_state(path=str(SESSION_PATH/"state.json"))
        await browser.close()
        print("✅ 세션 저장 완료")

async def _upload_session(items):
    results = []
    async with async_playwright() as p:
        SESSION_PATH.mkdir(exist_ok=True)
        state = str(SESSION_PATH/"state.json") if (SESSION_PATH/"state.json").exists() else None
        browser = await p.chromium.launch(headless=False, slow_mo=80,
                    args=["--no-sandbox","--disable-blink-features=AutomationControlled"])
        context = await browser.new_context(storage_state=state, viewport={"width":1280,"height":900},
                    user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36")

        # 로그인 확인
        page = await context.new_page()
        await page.goto(STUDIO_URL, timeout=TIMEOUT)
        await page.wait_for_load_state("networkidle")
        if "accounts.google" in page.url:
            await browser.close()
            return [BrowserUploadResult(m.title,"login_required",error="--login 먼저 실행하세요") for m in items]
        await page.close()

        for i, meta in enumerate(items):
            print(f"\n[{i+1}/{len(items)}] {meta.title[:50]}")
            page = await context.new_page()
            try:
                await page.goto(STUDIO_URL, timeout=TIMEOUT)
                await page.wait_for_load_state("networkidle")

                # 업로드 버튼
                btn = page.locator('button[aria-label="동영상 만들기"], button[aria-label="CREATE"]').first
                await btn.wait_for(state="visible", timeout=TIMEOUT)
                await btn.click()
                await page.wait_for_timeout(800)
                await page.locator('tp-yt-paper-item:has-text("동영상 업로드"), tp-yt-paper-item:has-text("Upload video")').first.click()

                # 파일 선택
                await page.locator('input[type="file"]').set_input_files(meta.video_path)
                await page.wait_for_selector('ytcp-uploads-dialog', timeout=TIMEOUT)
                await page.wait_for_timeout(2000)

                # 제목
                title_inp = page.locator('#title-textarea #input').first
                await title_inp.wait_for(state="visible", timeout=TIMEOUT)
                await title_inp.click()
                await title_inp.fill("")
                await title_inp.type(meta.title[:100], delay=30)

                # 설명
                if meta.description:
                    desc = meta.description
                    if meta.tags: desc += "\n\n" + " ".join([f"#{t.replace(' ','')}" for t in meta.tags[:5]])
                    desc += "\n\n#Shorts #Short #YouTubeShorts"
                    await page.locator('#description-textarea #input').first.click()
                    await page.locator('#description-textarea #input').first.type(desc, delay=10)

                # 아동용
                kids_sel = 'MADE_FOR_KIDS' if meta.made_for_kids else 'NOT_MADE_FOR_KIDS'
                await page.locator(f'#made-for-kids-group tp-yt-paper-radio-button[name="{kids_sel}"]').click()

                # 다음 3회
                for _ in range(3):
                    nb = page.locator('ytcp-button#next-button').first
                    await nb.wait_for(state="visible", timeout=TIMEOUT)
                    await nb.click()
                    await page.wait_for_timeout(1500)

                # 공개 설정
                pm = {"public":"PUBLIC","private":"PRIVATE","unlisted":"UNLISTED"}
                await page.locator(f'tp-yt-paper-radio-button[name="{pm.get(meta.privacy,"PUBLIC")}"]').first.wait_for(state="visible",timeout=TIMEOUT)
                await page.locator(f'tp-yt-paper-radio-button[name="{pm.get(meta.privacy,"PUBLIC")}"]').first.click()

                # 게시
                await page.locator('ytcp-button#done-button').first.wait_for(state="visible",timeout=TIMEOUT)
                await page.locator('ytcp-button#done-button').first.click()
                await page.wait_for_timeout(3000)

                url = ""
                try:
                    el = page.locator('ytcp-video-info a[href*="youtu"]').first
                    if await el.is_visible(): url = await el.get_attribute("href") or ""
                except: pass

                print(f"  ✅ {url or '완료'}")
                results.append(BrowserUploadResult(meta.title, "ok", youtube_url=url))
            except Exception as e:
                print(f"  ❌ {e}")
                results.append(BrowserUploadResult(meta.title, "error", error=str(e)))
            finally:
                await page.close()

            if i < len(items)-1:
                print("  15초 대기...")
                await asyncio.sleep(15)

        await context.storage_state(path=str(SESSION_PATH/"state.json"))
        await browser.close()
    return results

def batch_upload_browser(items):
    if not PLAYWRIGHT_OK:
        print("pip install playwright && playwright install chromium"); return []
    print(f"\n{'='*50}\n[BATCH UPLOAD BROWSER] {len(items)}개\n{'='*50}")
    results_raw = asyncio.run(_upload_session(items))
    results = [{"title":r.title,"status":r.status,"youtube_url":r.youtube_url,"error":r.error} for r in results_raw]
    ok   = sum(1 for r in results if r["status"]=="ok")
    fail = sum(1 for r in results if r["status"]!="ok")
    print(f"\n[DONE] ✅ {ok} | ❌ {fail}")
    return results
