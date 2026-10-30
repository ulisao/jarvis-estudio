import { loadFont } from "@remotion/fonts";
import { cancelRender, continueRender, delayRender, staticFile } from "remotion";

// Vendored Geist / Geist Mono (public/fonts): nothing is requested from the network.
const handle = delayRender("Cargando Geist y Geist Mono");

const sans = [400, 500, 600] as const;
const mono = [400, 500] as const;

Promise.all([
  ...sans.map((w) =>
    loadFont({
      family: "Geist",
      url: staticFile(`fonts/geist-sans-latin-${w}-normal.woff2`),
      weight: String(w),
    }),
  ),
  ...mono.map((w) =>
    loadFont({
      family: "Geist Mono",
      url: staticFile(`fonts/geist-mono-latin-${w}-normal.woff2`),
      weight: String(w),
    }),
  ),
])
  .then(() => continueRender(handle))
  .catch((e) => cancelRender(e));
