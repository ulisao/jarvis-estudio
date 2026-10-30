import React from "react";
import { spring, useCurrentFrame, useVideoConfig } from "remotion";

/**
 * Sober entrance: 0..1 progress of a heavily damped spring (no overshoot),
 * ~10 frames long, optionally delayed.
 */
export function useEntrada(retraso = 0, duracion = 11): number {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return spring({
    frame: frame - retraso,
    fps,
    config: { damping: 200 },
    durationInFrames: duracion,
  });
}

export const Entra: React.FC<{
  retraso?: number;
  distancia?: number;
  style?: React.CSSProperties;
  children: React.ReactNode;
}> = ({ retraso = 0, distancia = 22, style, children }) => {
  const p = useEntrada(retraso);
  return (
    <div
      style={{
        opacity: p,
        transform: `translateY(${(1 - p) * distancia}px)`,
        ...style,
      }}
    >
      {children}
    </div>
  );
};
