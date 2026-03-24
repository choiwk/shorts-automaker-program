// scripts/render-batch.mjs — 파이프라인 결과 일괄 렌더링
import path from "path";
import fs   from "fs";
import { fileURLToPath } from "url";
import { bundle }        from "@remotion/bundler";
import { renderMedia, selectComposition } from "@remotion/renderer";

const __dirname    = path.dirname(fileURLToPath(import.meta.url));
const ROOT_DIR     = path.resolve(__dirname, "..");
const PIPELINE_DIR = path.resolve(ROOT_DIR, "shorts-auto-pipe");
const RESULTS_DIR  = path.join(PIPELINE_DIR, "output/results");
const VIDEOS_DIR   = path.join(PIPELINE_DIR, "output/videos");
const MP3_DIR      = path.join(PIPELINE_DIR, "output/mp3");
const OUTPUT_DIR   = path.join(ROOT_DIR, "output/rendered");
const PUBLIC_DIR   = path.join(ROOT_DIR, "public");   // ← Remotion 정적 파일 폴더
const ENTRY_POINT  = path.join(ROOT_DIR, "src/index.ts");
const FPS          = 30;

const args     = process.argv.slice(2);
const limitIdx = args.indexOf("--limit");
const MAX      = limitIdx >= 0 ? parseInt(args[limitIdx + 1]) : Infinity;

// public 폴더에 영상/오디오 복사 후 상대 경로 반환
function copyToPublic(srcPath, subDir) {
  const dir  = path.join(PUBLIC_DIR, subDir);
  fs.mkdirSync(dir, { recursive: true });
  const dest = path.join(dir, path.basename(srcPath));
  if (!fs.existsSync(dest)) fs.copyFileSync(srcPath, dest);
  return `${subDir}/${path.basename(srcPath)}`;   // staticFile 용 상대 경로
}

function findLatestResult() {
  if (!fs.existsSync(RESULTS_DIR)) throw new Error(`결과 폴더 없음: ${RESULTS_DIR}`);
  const files = fs.readdirSync(RESULTS_DIR).filter(f => f.endsWith(".json"))
    .map(f => ({ name: f, mtime: fs.statSync(path.join(RESULTS_DIR, f)).mtimeMs }))
    .sort((a, b) => b.mtime - a.mtime);
  if (!files.length) throw new Error("결과 JSON 없음");
  return path.join(RESULTS_DIR, files[0].name);
}

async function renderOne(bundled, { videoId, title, channelName, subtitleText }, i, total) {
  const videoSrcAbs = path.join(VIDEOS_DIR, `${videoId}.mp4`);
  const audioSrcAbs = path.join(MP3_DIR,    `${videoId}.mp3`);
  const outPath     = path.join(OUTPUT_DIR, `${videoId}_shorts.mp4`);

  console.log(`\n[${i+1}/${total}] ${title?.slice(0,50)}`);
  if (fs.existsSync(outPath) && fs.statSync(outPath).size > 100_000) {
    console.log("  ⏭️  스킵"); return { videoId, status: "skip" };
  }
  if (!fs.existsSync(videoSrcAbs)) {
    console.log("  ❌ 영상 없음"); return { videoId, status: "error" };
  }

  // ── public/ 폴더로 복사 → 상대 경로로 전달 ──────────────
  const videoSrc = copyToPublic(videoSrcAbs, "videos");
  const audioSrc = fs.existsSync(audioSrcAbs) ? copyToPublic(audioSrcAbs, "mp3") : "";
  console.log(`  → 영상: ${videoSrc}`);

  try {
    const comp = await selectComposition({
      serveUrl: bundled, id: "ShortsVideo",
      inputProps: {
        videoSrc,    // 상대 경로 (staticFile 방식)
        audioSrc,
        title:       title || videoId,
        channelName: channelName || "shorts_auto",
        showSubtitle: Boolean(subtitleText),
        subtitleText: subtitleText || "",
      },
      durationInFrames: FPS * 30, fps: FPS,
    });

    await renderMedia({
      composition: comp, serveUrl: bundled, codec: "h264",
      outputLocation: outPath, inputProps: comp.defaultProps,
      onProgress: ({ progress }) => process.stdout.write(`\r  렌더링: ${Math.round(progress * 100)}%`),
      videoBitrate: "8M", audioBitrate: "192k",
    });

    const mb = (fs.statSync(outPath).size / 1_000_000).toFixed(1);
    console.log(`\n  ✅ ${mb}MB → ${outPath}`);
    return { videoId, status: "ok", outPath };
  } catch(e) {
    console.error(`\n  ❌ ${e.message}`);
    return { videoId, status: "error", error: e.message };
  }
}

async function main() {
  const resultPath = findLatestResult();
  const data       = JSON.parse(fs.readFileSync(resultPath, "utf-8"));
  const ttsMap     = Object.fromEntries((data.tts_results || []).map(t => [t.video_id, t]));

  const targets = (data.safe_videos || []).slice(0, MAX).map(entry => ({
    videoId:      entry.video.video_id,
    title:        entry.video.title,
    channelName:  `@${entry.video.channel_title.replace(/\s+/g,"_").toLowerCase()}`,
    subtitleText: ttsMap[entry.video.video_id]?.script || "",
  }));

  if (!targets.length) { console.log("렌더링할 영상 없음"); return; }

  fs.mkdirSync(OUTPUT_DIR, { recursive: true });
  fs.mkdirSync(PUBLIC_DIR, { recursive: true });

  console.log(`\n${"=".repeat(50)}\n[BATCH RENDER] ${targets.length}개\n${"=".repeat(50)}`);
  console.log("번들링 중...");

  const bundled = await bundle({
    entryPoint: ENTRY_POINT,
    webpackOverride: c => c,
    publicDir: PUBLIC_DIR,   // ← public 폴더를 정적 파일 루트로 지정
  });

  const results = [];
  for (let i = 0; i < targets.length; i++) {
    results.push(await renderOne(bundled, targets[i], i, targets.length));
  }

  const ok   = results.filter(r => r.status === "ok").length;
  const skip = results.filter(r => r.status === "skip").length;
  const fail = results.filter(r => r.status === "error").length;
  console.log(`\n${"=".repeat(50)}\n✅ ${ok} | ⏭️ ${skip} | ❌ ${fail}\n출력: ${OUTPUT_DIR}\n${"=".repeat(50)}`);
}

main().catch(e => { console.error("❌", e.message); process.exit(1); });
