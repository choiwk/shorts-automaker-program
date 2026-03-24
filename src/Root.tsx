import React from "react";
import { Composition } from "remotion";
import { ShortsVideo, ShortsVideoProps } from "./compositions/ShortsVideo";

const FPS    = 30;
const WIDTH  = 1080;
const HEIGHT = 1920;

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="ShortsVideo"
      component={ShortsVideo}
      durationInFrames={FPS * 30}
      fps={FPS}
      width={WIDTH}
      height={HEIGHT}
      defaultProps={{
        videoSrc:     "",
        audioSrc:     "",
        title:        "비글미 넘치는 아내와\n결혼하면 생기는 일",
        channelName:  "lukyanov_life",
        showSubtitle: true,
        subtitleText: "ㅋㅋㅋㅋㅋㅋㅋㅋ (민망)",
      } satisfies ShortsVideoProps}
    />
  );
};
