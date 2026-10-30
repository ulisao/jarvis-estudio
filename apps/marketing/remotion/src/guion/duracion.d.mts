export const FPS: number;
export function framesDelReel(
  guion: { escenas: { duracion_s?: number }[] },
  fps?: number,
): number;
export function limitesEscenas(
  guion: { escenas: { duracion_s?: number }[] },
  fps?: number,
): { desde: number; duracion: number }[];
