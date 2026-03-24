import React from "react";
import {
  AbsoluteFill, Audio, Video,
  useCurrentFrame, useVideoConfig,
  interpolate, Sequence, staticFile
} from "remotion";
import { TitleOverlay }    from "../components/TitleOverlay";
import { SubtitleOverlay } from "../components/SubtitleOverlay";
import { CopyrightBar }    from "../components/CopyrightBar";

export interface ShortsVideoProps {
  videoSrc:     string;
  audioSrc:     string;
  title:        string;
  channelName:  string;
  showSubtitle: boolean;
  subtitleText: string;
}

// 레이아웃 상수 (1080x1920 기준)
const TITLE_HEIGHT  = 280;  // 상단 노란 제목 바
const BOTTOM_HEIGHT = 360;  // 하단 검정 바
const VIDEO_HEIGHT  = 1920 - TITLE_HEIGHT - BOTTOM_HEIGHT; // 1280

export const ShortsVideo: React.FC<ShortsVideoProps> = ({
  videoSrc, audioSrc, title, channelName,
  showSubtitle, subtitleText,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  const fadeIn  = interpolate(frame, [0, fps * 0.5], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const fadeOut = interpolate(frame, [durationInFrames - fps * 0.5, durationInFrames], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });

  const resolvedVideo = videoSrc ? staticFile(videoSrc) : "";
  const resolvedAudio = audioSrc ? staticFile(audioSrc) : "";

  return (
    <AbsoluteFill style={{ opacity: Math.min(fadeIn, fadeOut), backgroundColor: "#000" }}>

      {/* ── 중앙 영상 영역 ── */}
      <div
        style={{
          position: "absolute",
          top: TITLE_HEIGHT,
          left: 0,
          right: 0,
          height: VIDEO_HEIGHT,
          backgroundColor: "#000",
          overflow: "hidden",
        }}
      >
        {resolvedVideo ? (
          <Video
            src={resolvedVideo}
            style={{
              width: "100%",
              height: "100%",
              objectFit: "contain",
            }}
            volume={0}
          />
        ) : (
          <div style={{ width: "100%", height: "100%", backgroundColor: "#111" }} />
        )}

        {/* 자막 — 영상 영역 내부 하단에 표시 */}
        {showSubtitle && (
          <Sequence from={fps * 1} durationInFrames={durationInFrames - fps}>
            <SubtitleOverlay
              text={subtitleText}
              frame={frame - fps}
              totalFrames={durationInFrames - fps}
            />
          </Sequence>
        )}
      </div>

      {/* ── 상단 노란 제목 바 ── */}
      <TitleOverlay title={title} frame={frame} fps={fps} />

      {/* ── 하단 검정 바 + 저작권 ── */}
      <CopyrightBar channelName={channelName} />

      {/* ── 오디오 ── */}
      {resolvedAudio && <Audio src={resolvedAudio} volume={1} />}
    </AbsoluteFill>
  );
};
