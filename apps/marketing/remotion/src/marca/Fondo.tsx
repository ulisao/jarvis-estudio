import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { COLOR, GLOW } from "./tokens";

const D = 1100;

/** Canvas + the two signature glows. `deriva` adds a very slow drift (reel). */
export const Fondo: React.FC<{ deriva?: boolean }> = ({ deriva = false }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = deriva ? frame / fps : 0;
  const dx = Math.sin(t * 0.32) * 34;
  const dy = Math.cos(t * 0.26) * 28;
  return (
    <AbsoluteFill style={{ backgroundColor: COLOR.fondo, overflow: "hidden" }}>
      <div
        style={{
          position: "absolute",
          left: -380,
          top: -380,
          width: D,
          height: D,
          background: GLOW.violeta,
          transform: `translate(${dx}px, ${dy}px)`,
        }}
      />
      <div
        style={{
          position: "absolute",
          right: -420,
          bottom: -420,
          width: D,
          height: D,
          background: GLOW.ambar,
          transform: `translate(${-dx}px, ${-dy}px)`,
        }}
      />
    </AbsoluteFill>
  );
};

/** Extra teal + wine glows used on covers and closings. */
export const BrillosExtra: React.FC = () => (
  <>
    <div
      style={{
        position: "absolute",
        right: -460,
        top: 120,
        width: D,
        height: D,
        background: GLOW.teal,
      }}
    />
    <div
      style={{
        position: "absolute",
        left: -480,
        bottom: 80,
        width: D,
        height: D,
        background: GLOW.vino,
      }}
    />
  </>
);
