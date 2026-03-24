// src/components/TitleOverlay.tsx — 검정 배경 + 1줄 노란 볼드 + 2줄 흰색 볼드
import React from "react";
import { interpolate, spring } from "remotion";

interface Props {
  title: string;
  frame: number;
  fps: number;
}

export const TitleOverlay: React.FC<Props> = ({ title, frame, fps }) => {
  const slideDown = spring({
    frame,
    fps,
    from: -100,
    to: 0,
    config: { damping: 18, stiffness: 120, mass: 0.8 },
  });

  const opacity = interpolate(frame, [0, fps * 0.3], [0, 1], {
    extrapolateRight: "clamp",
  });

  const lines = title.split("\n");

  return (
    <div
      style={{
        position: "absolute",
        top: 0,
        left: 0,
        right: 0,
        height: 280,
        backgroundColor: "#000000",
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        padding: "20px 40px",
        opacity,
        transform: `translateY(${slideDown}px)`,
      }}
    >
      {lines.map((line, i) => (
        <div
          key={i}
          style={{
            fontSize: 72,
            fontFamily: "'Noto Sans KR', 'Apple SD Gothic Neo', sans-serif",
            fontWeight: 900,
            color: i === 0 ? "#FFE600" : "#FFFFFF",
            lineHeight: 1.3,
            textAlign: "center",
            wordBreak: "keep-all",
            textShadow: "0 2px 4px rgba(0,0,0,0.3)",
            letterSpacing: "-0.02em",
          }}
        >
          {line}
        </div>
      ))}
    </div>
  );
};
