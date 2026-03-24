// src/components/CopyrightBar.tsx — 하단 검정 배경 + (C) 채널명
import React from "react";

interface Props {
  channelName: string;
}

export const CopyrightBar: React.FC<Props> = ({ channelName }) => (
  <div
    style={{
      position: "absolute",
      bottom: 0,
      left: 0,
      right: 0,
      height: 360,
      backgroundColor: "#000000",
      display: "flex",
      alignItems: "flex-end",
      justifyContent: "center",
      paddingBottom: 40,
    }}
  >
    <span
      style={{
        fontSize: 28,
        fontFamily: "'Noto Sans KR', 'Apple SD Gothic Neo', sans-serif",
        fontWeight: 400,
        fontStyle: "italic",
        color: "rgba(255, 255, 255, 0.5)",
        letterSpacing: "0.04em",
      }}
    >
      {"\u00A9"} {channelName}
    </span>
  </div>
);
