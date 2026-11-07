// Shared render logic for the CLI (scripts/render.mjs) and the render service (server.mjs).
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderMedia, renderStill, selectComposition } from "@remotion/renderer";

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
 * Renders a validated guion into `carpeta` (created if missing).
 * reel -> reel.mp4; carrusel/historia -> 01.png…; historia also stickers.txt (last).
 * Returns the file names relative to `carpeta`.
 */
export async function renderizarGuion({ guion, serveUrl, carpeta, onProgreso, concurrency }) {
  mkdirSync(carpeta, { recursive: true });
  if (guion.formato === "reel") {
    const comp = await selectComposition({ serveUrl, id: "Reel", inputProps: guion });
    await renderMedia({
      composition: comp,
      serveUrl,
      codec: "h264",
      pixelFormat: "yuv420p",
      crf: 18,
      outputLocation: join(carpeta, "reel.mp4"),
      inputProps: guion,
      concurrency: concurrency ?? null,
      onProgress: onProgreso ? ({ progress }) => onProgreso(progress) : undefined,
    });
    return ["reel.mp4"];
  }
  const id = guion.formato === "historia" ? "Historia" : "Carrusel";
  const comp = await selectComposition({ serveUrl, id, inputProps: guion });
  const archivos = [];
  for (let i = 0; i < guion.escenas.length; i++) {
    await renderStill({
      composition: comp,
      serveUrl,
      output: join(carpeta, nombrePlaca(i)),
      frame: i,
      inputProps: guion,
      imageFormat: "png",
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
