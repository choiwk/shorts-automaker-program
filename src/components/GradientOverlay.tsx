import React from "react";
import { AbsoluteFill } from "remotion";
import { OverlayStyle } from "../compositions/ShortsVideo";

const OVERLAYS: Record<OverlayStyle, React.CSSProperties> = {
  dark:     { background: "linear-gradient(to bottom, rgba(0,0,0,0.65) 0%, rgba(0,0,0,0.10) 35%, rgba(0,0,0,0.10) 60%, rgba(0,0,0,0.75) 100%)" },
  light:    { background: "linear-gradient(to bottom, rgba(255,255,255,0.35) 0%, rgba(255,255,255,0) 35%, rgba(0,0,0,0.55) 100%)" },
  gradient: { background: "linear-gradient(160deg, rgba(15,15,40,0.80) 0%, rgba(0,0,0,0) 50%, rgba(20,10,50,0.70) 100%)" },
};

export const GradientOverlay: React.FC<{ style: OverlayStyle }> = ({ style }) => (
  <AbsoluteFill style={OVERLAYS[style]} />
);
