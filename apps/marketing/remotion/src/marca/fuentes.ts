import { loadFont } from "@remotion/fonts";
import { cancelRender, continueRender, delayRender, staticFile } from "remotion";

// Tipografías de la marca (DESIGN.md, 2026-12), vendorizadas en public/fonts (OFL): Instrument Sans
// (variable, 400–600), Instrument Serif itálica (palabra de énfasis) e IBM Plex Mono (kickers).
// Nada se pide a la red.
const handle = delayRender("Cargando Instrument Sans, Instrument Serif e IBM Plex Mono");

Promise.all([
  ...[400, 500, 600].map((w) =>
    loadFont({ family: "Instrument Sans", url: staticFile("fonts/instrument-sans.ttf"), weight: String(w) }),
  ),
  loadFont({
    family: "Instrument Serif",
    url: staticFile("fonts/instrument-serif-italic.ttf"),
    weight: "400",
    style: "italic",
  }),
  ...[400, 500].map((w) =>
    loadFont({ family: "IBM Plex Mono", url: staticFile(`fonts/ibm-plex-mono-${w}.ttf`), weight: String(w) }),
  ),
])
  .then(() => continueRender(handle))
  .catch((e) => cancelRender(e));
