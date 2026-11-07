// Render service (12.R1). POST /render {guion, destino} -> {archivos}; GET /healthz.
//   MEDIA_ROOT (default /media)  PORT (default 3000)  RENDER_COLA_MAX (default 3)
import { createServer } from "node:http";
import { existsSync, readdirSync, rmSync } from "node:fs";
import { isAbsolute, join, relative, resolve, sep } from "node:path";
import { pathToFileURL } from "node:url";
import { errorGrabacion, validarGuion } from "./src/guion/validar.mjs";

const MAX_BODY = 1024 * 1024;
const DESTINO_PIEZA = /^marketing\/\d+\/\d+$/;
const DESTINO_OK = /^[A-Za-z0-9._-]+(\/[A-Za-z0-9._-]+)*$/;

/** Returns an error message, or null when `destino` is a safe relative path. */
export function errorDestino(destino) {
  if (typeof destino !== "string" || destino === "") return "destino: debe ser un texto no vacío";
  if (isAbsolute(destino) || destino.startsWith("/") || destino.startsWith("\\") || /^[A-Za-z]:/.test(destino))
    return "destino: no puede ser una ruta absoluta";
  if (destino.split(/[\/]/).some((p) => p === ".." || p === "." || p === ""))
    return 'destino: no puede contener ".." ni segmentos vacíos';
  if (!DESTINO_OK.test(destino)) return "destino: solo letras, números, '.', '_', '-' y '/'";
  if (!DESTINO_PIEZA.test(destino)) return "destino: debe ser marketing/<pieza>/<version>";
  return null;
}

function responder(res, estado, cuerpo) {
  const texto = JSON.stringify(cuerpo);
  res.writeHead(estado, { "content-type": "application/json; charset=utf-8", "content-length": Buffer.byteLength(texto) });
  res.end(texto);
}

function leerCuerpo(req) {
  return new Promise((resolver, rechazar) => {
    const partes = [];
    let total = 0;
    req.on("data", (c) => {
      total += c.length;
      if (total > MAX_BODY) {
        rechazar(Object.assign(new Error("cuerpo demasiado grande"), { estado: 413 }));
        req.destroy();
      } else partes.push(c);
    });
    req.on("end", () => resolver(Buffer.concat(partes).toString("utf8")));
    req.on("error", rechazar);
  });
}

/** Removes the outputs of a previous render so a redo with fewer screens leaves nothing stale. */
function limpiarSalidas(carpeta) {
  if (!existsSync(carpeta)) return;
  for (const f of readdirSync(carpeta)) {
    if (/^\d{2}\.png$/.test(f) || f === "reel.mp4" || f === "stickers.txt") rmSync(join(carpeta, f), { force: true });
  }
}

/**
 * @param {{ mediaRoot: string, renderizar: (o:{guion:object, carpeta:string}) => Promise<string[]>,
 *           listo?: () => boolean, colaMax?: number, validar?: typeof validarGuion }} o
 */
export function crearServidor({ mediaRoot, renderizar, listo = () => true, colaMax = 3, validar = validarGuion }) {
  const raiz = resolve(mediaRoot);
  let activo = false;
  const esperando = [];

  async function turno() {
    if (!activo) {
      activo = true;
      return;
    }
    await new Promise((r) => esperando.push(r));
  }
  function liberar() {
    const siguiente = esperando.shift();
    if (siguiente) siguiente(); // the slot passes straight to the next one
    else activo = false;
  }

  return createServer(async (req, res) => {
    try {
      const { pathname } = new URL(req.url, "http://x");
      if (req.method === "GET" && pathname === "/healthz") {
        return listo() ? responder(res, 200, { status: "ok" }) : responder(res, 503, { status: "iniciando" });
      }
      if (pathname !== "/render") return responder(res, 404, { error: "no encontrado" });
      if (req.method !== "POST") return responder(res, 405, { error: "usar POST" });

      let cuerpo;
      try {
        cuerpo = JSON.parse(await leerCuerpo(req));
      } catch (e) {
        if (e.estado) return responder(res, e.estado, { error: e.message });
        return responder(res, 400, { errores: ["el cuerpo no es JSON válido"] });
      }
      if (!cuerpo || typeof cuerpo !== "object" || Array.isArray(cuerpo))
        return responder(res, 400, { errores: ["el cuerpo debe ser un objeto {guion, destino}"] });

      const errDestino = errorDestino(cuerpo.destino);
      if (errDestino) return responder(res, 400, { errores: [errDestino] });
      const carpeta = resolve(raiz, cuerpo.destino);
      if (carpeta !== raiz && !carpeta.startsWith(raiz + sep))
        return responder(res, 400, { errores: ["destino: fuera de MEDIA_ROOT"] });

      const v = validar(cuerpo.guion);
      if (!v.ok) return responder(res, 400, { errores: v.errores });

      const errGrabacion = errorGrabacion(cuerpo.guion, carpeta);
      if (errGrabacion) return responder(res, 400, { errores: [errGrabacion] });

      if (!listo()) return responder(res, 503, { error: "el servicio todavía está iniciando" });
      if (activo && esperando.length >= colaMax)
        return responder(res, 429, { error: `cola llena (${colaMax} esperando); reintentá más tarde` });

      await turno();
      try {
        limpiarSalidas(carpeta);
        const archivos = await renderizar({ guion: cuerpo.guion, carpeta });
        const rel = archivos.map((a) => relative(raiz, join(carpeta, a)).split(sep).join("/"));
        return responder(res, 200, { archivos: rel });
      } finally {
        liberar();
      }
    } catch (e) {
      console.error("render falló:", e);
      if (!res.headersSent) responder(res, 500, { error: String(e?.message ?? e).slice(0, 500) });
    }
  });
}

async function main() {
  const { ensureBrowser } = await import("@remotion/renderer");
  const { empaquetar, renderizarGuion } = await import("./scripts/renderizar.mjs");
  const mediaRoot = process.env.MEDIA_ROOT ?? "/media";
  const puerto = Number(process.env.PORT ?? 3000);
  const concurrency = process.env.RENDER_CONCURRENCY ? Number(process.env.RENDER_CONCURRENCY) : undefined;
  let serveUrl = null;
  const servidor = crearServidor({
    mediaRoot,
    listo: () => serveUrl !== null,
    colaMax: Number(process.env.RENDER_COLA_MAX ?? 3),
    renderizar: ({ guion, carpeta }) => renderizarGuion({ guion, serveUrl, carpeta, concurrency }),
  });
  servidor.listen(puerto, "0.0.0.0", () => console.log(`render escuchando en :${puerto}, MEDIA_ROOT=${mediaRoot}`));
  await ensureBrowser();
  serveUrl = await empaquetar(); // once; every render reuses it
  console.log("bundle listo");
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) {
  main().catch((e) => {
    console.error(e);
    process.exit(1);
  });
}
