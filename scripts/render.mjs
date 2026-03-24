// scripts/render.mjs — 단일 영상 렌더링
// 사용법: node scripts/render.mjs <video_id> [--job <job_file>]

import path from "path";
import fs   from "fs";
import { fileURLToPath } from "url";
import { bundle }        from "@remotion/bundler";
import { renderMedia, selectComposition } from "@remotion/renderer";

const __dirname    = path.dirname(fileURLToPath(import.meta.url));
const ROOT_DIR     = path.resolve(__dirname, "..");
const PIPELINE_DIR = path.resolve(ROOT_DIR, "shorts-auto-pipe");
const VIDEOS_DIR   = path.join(PIPELINE_DIR, "output/videos");
const MP3_DIR      = path.join(PIPELINE_DIR, "output/mp3");
const OUTPUT_DIR   = path.join(ROOT_DIR, "output/rendered");
const PUBLIC_DIR   = path.join(ROOT_DIR, "public");
const ENTRY_POINT  = path.join(ROOT_DIR, "src/index.ts");

// ── 인자 파싱 ──
const args    = process.argv.slice(2);
const videoId = args.find(a => !a.startsWith("--"));
const jobIdx  = args.indexOf("--job");
const jobFile = jobIdx >= 0 ? args[jobIdx + 1] : null;
const progIdx = args.indexOf("--progress-file");
const progressFile = progIdx >= 0 ? args[progIdx + 1] : null;
const vidFileIdx = args.indexOf("--video-file");
const videoFileOverride = vidFileIdx >= 0 ? args[vidFileIdx + 1] : null;

if (!videoId) { console.error("사용법: node scripts/render.mjs <video_id> [--job <job_file>] [--progress-file <path>]"); process.exit(1); }

function writeProgress(stage, percent) {
  if (!progressFile) return;
  try {
    fs.writeFileSync(progressFile, JSON.stringify({ stage, percent, ts: Date.now() }));
  } catch {}
}

// public/ 폴더에 복사 후 상대 경로 반환
function copyToPublic(srcPath, subDir) {
  const dir  = path.join(PUBLIC_DIR, subDir);
  fs.mkdirSync(dir, { recursive: true });
  const dest = path.join(dir, path.basename(srcPath));
  if (!fs.existsSync(dest)) fs.copyFileSync(srcPath, dest);
  return `${subDir}/${path.basename(srcPath)}`;
}

async function main() {
  const videoSrcAbs = videoFileOverride || path.join(VIDEOS_DIR, `${videoId}.mp4`);
  const audioSrcAbs = path.join(MP3_DIR,    `${videoId}.mp3`);
  const outPath     = path.join(OUTPUT_DIR, `${videoId}_shorts.mp4`);

  if (!fs.existsSync(videoSrcAbs)) { console.error(`❌ 영상 없음: ${videoSrcAbs}`); process.exit(1); }
  fs.mkdirSync(OUTPUT_DIR, { recursive: true });
  fs.mkdirSync(PUBLIC_DIR, { recursive: true });

  // public/ 에 복사 → staticFile용 상대 경로
  const videoSrc = copyToPublic(videoSrcAbs, "videos");
  const audioSrc = fs.existsSync(audioSrcAbs) ? copyToPublic(audioSrcAbs, "mp3") : "";

  // job 파일에서 메타데이터 읽기
  let title       = videoId;
  let channelName = "shorts_auto";
  let subtitleText = "";
  let showSubtitle = false;

  if (jobFile && fs.existsSync(jobFile)) {
    try {
      const job = JSON.parse(fs.readFileSync(jobFile, "utf-8"));
      title        = job.video_info?.title || videoId;
      channelName  = `@${(job.video_info?.channel_title || "shorts_auto").replace(/\s+/g, "_").toLowerCase()}`;
      subtitleText = job.script || job.tts_result?.script || "";
      showSubtitle = Boolean(subtitleText);
    } catch(e) {
      console.warn(`⚠️ job 파일 읽기 실패: ${e.message}`);
    }
  }

  const FPS = 30;
  const durationInFrames = FPS * 30;

  console.log(`\n[RENDER] ${videoId}`);
  console.log(`  제목: ${title.slice(0, 50)}`);
  console.log(`  영상: ${videoSrc}`);
  console.log(`  오디오: ${audioSrc || "(없음)"}`);
  console.log("번들링 중...");
  writeProgress("bundling", 0);

  const bundled = await bundle({
    entryPoint: ENTRY_POINT,
    webpackOverride: (c) => c,
    publicDir: PUBLIC_DIR,
  });

  const inputProps = {
    videoSrc, audioSrc, title, channelName,
    showSubtitle, subtitleText,
  };

  const composition = await selectComposition({
    serveUrl: bundled, id: "ShortsVideo",
    inputProps, durationInFrames, fps: FPS,
  });

  console.log("렌더링 중...");
  writeProgress("rendering", 0);
  await renderMedia({
    composition, serveUrl: bundled, codec: "h264",
    outputLocation: outPath, inputProps,
    onProgress: ({ progress }) => {
      const pct = Math.round(progress * 100);
      process.stdout.write(`\r  ${pct}%`);
      writeProgress("rendering", pct);
    },
    videoBitrate: "8M", audioBitrate: "192k",
  });

  writeProgress("done", 100);
  const mb = (fs.statSync(outPath).size / 1_000_000).toFixed(1);
  console.log(`\n✅ 완료: ${outPath} (${mb}MB)`);
}

main().catch((e) => { console.error("❌", e.message); process.exit(1); });
