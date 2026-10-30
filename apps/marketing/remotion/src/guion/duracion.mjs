// Duration helpers shared by the Remotion root (webpack) and Node scripts/tests.
export const FPS = 30;

/** Total reel length in frames: round(sum(duracion_s) * fps). */
export function framesDelReel(guion, fps = FPS) {
  const total = guion.escenas.reduce((acc, e) => acc + (e.duracion_s ?? 0), 0);
  return Math.round(total * fps);
}

/**
 * Start frame and length of each scene. Boundaries come from the cumulative
 * seconds so rounding never drifts: the last scene always ends at
 * framesDelReel(guion).
 */
export function limitesEscenas(guion, fps = FPS) {
  let acumulado = 0;
  let desde = 0;
  return guion.escenas.map((e) => {
    acumulado += e.duracion_s ?? 0;
    const hasta = Math.round(acumulado * fps);
    const limite = { desde, duracion: hasta - desde };
    desde = hasta;
    return limite;
  });
}
