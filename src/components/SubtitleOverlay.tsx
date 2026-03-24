// src/components/SubtitleOverlay.tsx — 분홍/마젠타 텍스트 + 검정 외곽선
import React from "react";
import { interpolate } from "remotion";

interface Props { text: string; frame: number; totalFrames: number; }

export const SubtitleOverlay: React.FC<Props> = ({ text, frame }) => {
  const charsToShow = Math.floor((frame / 30) * 32);
  const visibleText = text.slice(0, charsToShow);
  const words = visibleText.split(" ").filter(Boolean).slice(-7).join(" ");

  const opacity = interpolate(frame, [0, 15], [0, 1], { extrapolateRight: "clamp" });

  if (!words.trim()) return null;

  return (
    <div
      style={{
        position: "absolute",
        bottom: 60,
        left: 40,
        right: 40,
        opacity,
        textAlign: "center",
      }}
    >
      <p
        style={{
          margin: 0,
          fontSize: 48,
          fontFamily: "'Noto Sans KR', 'Apple SD Gothic Neo', sans-serif",
          fontWeight: 900,
          color: "#FF4DA6",
          lineHeight: 1.3,
          textAlign: "center",
          wordBreak: "keep-all",
          WebkitTextStroke: "2px #000000",
          paintOrder: "stroke fill",
          textShadow: "0 2px 8px rgba(0,0,0,0.6), 0 0 20px rgba(0,0,0,0.3)",
        }}
      >
        {words}
      </p>
    </div>
  );
};
