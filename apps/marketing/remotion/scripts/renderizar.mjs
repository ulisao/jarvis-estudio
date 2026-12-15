// Shared render logic for the CLI (scripts/render.mjs) and the render service (server.mjs).
import { copyFileSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderMedia, renderStill, selectComposition } from "@remotion/renderer";

// Chrome ya instalado (opcional): sin esto Remotion usa el chrome-headless-shell que baja `browser ensure`.
const NAVEGADOR = process.env.REMOTION_BROWSER_EXECUTABLE || null;
import { grabacionesReferidas } from "../src/guion/validar.mjs";

export const RAIZ = resolve(dirname(fileURLToPath(import.meta.url)), "..");

/** Bundles the guion-driven compositions (src/index-render.ts). Do it once and reuse the URL. */
export function empaquetar() {
  return bundle({
    entryPoint: join(RAIZ, "src", "index-render.ts"),
    publicDir: join(RAIZ, "public"),
  });
}

export const nombrePlaca = (i) => `${String(i + 1).padStart(2, "0")}.png`;

/** Text with the sticker suggestion of each screen of a historia (added by hand in Instagram). */
export function textoStickers(guion) {
  const total = guion.escenas.length;
  const lineas = [
    "Sugerencias de stickers (se agregan a mano en Instagram).",
    "Zona libre: centro, entre y ≈ 1100 y 1450 px de 1920. No pongas stickers sobre el texto ni sobre la franja de marca (y ≥ 1580).",
    "",
  ];
  guion.escenas.forEach((e, i) => {
    const n = `Pantalla ${i + 1} de ${total} (${nombrePlaca(i)})`;
    lineas.push(e.sticker ? `${n}: ${e.sticker}` : `${n}: sin sticker.`);
  });
  return lineas.join("\n") + "\n";
}

/**
 * Makes the recordings of the pieza visible to the bundle: copies `<pieza>/grabacion.ext` into
 * `<serveUrl>/public/grabaciones/<id>/` and points the guion at that copy (served by staticFile).
 * Returns the rewritten guion (the input is untouched) and a `limpiar()` to remove the copies.
 */
export function prepararGrabaciones(guion, { serveUrl, carpeta }) {
  const nombres = grabacionesReferidas(guion);
  const voz = guion.audio?.archivo;
  if (voz) nombres.push(voz);
  if (nombres.length === 0) return { guion, limpiar: () => {} };
  const id = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  const destino = join(serveUrl, "public", "grabaciones", id);
  mkdirSync(destino, { recursive: true });
  for (const n of nombres) copyFileSync(join(dirname(carpeta), n), join(destino, n));
  const mapa = (v) => (nombres.includes(v) ? `grabaciones/${id}/${v}` : v);
  const nuevo = {
    ...guion,
    ...(voz ? { audio: { ...guion.audio, archivo: mapa(voz) } } : {}),
    escenas: guion.escenas.map((e) => ({
      ...e,
      ...(typeof e.imagen === "string" ? { imagen: mapa(e.imagen) } : {}),
      ...(typeof e.video === "string" ? { video: mapa(e.video) } : {}),
    })),
  };
  return { guion: nuevo, limpiar: () => rmSync(destino, { recursive: true, force: true }) };
}

/**
 * Renders a validated guion into `carpeta` (created if missing).
 * reel -> reel.mp4; carrusel/historia -> 01.png…; historia also stickers.txt (last).
 * Returns the file names relative to `carpeta`.
 */
export async function renderizarGuion({ guion: guionOriginal, serveUrl, carpeta, onProgreso, concurrency }) {
  mkdirSync(carpeta, { recursive: true });
  const { guion, limpiar } = prepararGrabaciones(guionOriginal, { serveUrl, carpeta });
  try {
    return await renderizarGuionPreparado({ guion, serveUrl, carpeta, onProgreso, concurrency });
  } finally {
    limpiar();
  }
}

async function renderizarGuionPreparado({ guion, serveUrl, carpeta, onProgreso, concurrency }) {
  if (guion.formato === "reel") {
    const comp = await selectComposition({ serveUrl, id: "Reel", inputProps: guion, browserExecutable: NAVEGADOR });
    await renderMedia({
      composition: comp,
      serveUrl,
      codec: "h264",
      pixelFormat: "yuv420p",
      crf: 18,
      outputLocation: join(carpeta, "reel.mp4"),
      inputProps: guion,
      browserExecutable: NAVEGADOR,
      concurrency: concurrency ?? null,
      onProgress: onProgreso ? ({ progress }) => onProgreso(progress) : undefined,
    });
    return ["reel.mp4"];
  }
  const id = guion.formato === "historia" ? "Historia" : "Carrusel";
  const comp = await selectComposition({ serveUrl, id, inputProps: guion, browserExecutable: NAVEGADOR });
  const archivos = [];
  for (let i = 0; i < guion.escenas.length; i++) {
    await renderStill({
      composition: comp,
      serveUrl,
      output: join(carpeta, nombrePlaca(i)),
      frame: i,
      inputProps: guion,
      imageFormat: "png",
      browserExecutable: NAVEGADOR,
    });
    archivos.push(nombrePlaca(i));
    onProgreso?.((i + 1) / guion.escenas.length);
  }
  if (guion.formato === "historia") {
    writeFileSync(join(carpeta, "stickers.txt"), textoStickers(guion), "utf8");
    archivos.push("stickers.txt");
  }
  return archivos;
}
