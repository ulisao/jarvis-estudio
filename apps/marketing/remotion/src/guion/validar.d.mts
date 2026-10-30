export const REEL_MIN_S: number;
export const REEL_MAX_S: number;
export const CARRUSEL_MIN: number;
export const CARRUSEL_MAX: number;
export function validarGuion(
  guion: unknown,
  opciones?: { publicDir?: string },
): { ok: boolean; errores: string[] };
