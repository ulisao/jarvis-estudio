// Real render (needs Chromium: first run downloads chrome-headless-shell). Skip with RENDER_SKIP=1.
import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { crearServidor } from "../server.mjs";
import { empaquetar, renderizarGuion } from "../scripts/renderizar.mjs";

const omitir = process.env.RENDER_SKIP === "1" ? "RENDER_SKIP=1" : false;
const ejemplo = (n) => JSON.parse(readFileSync(new URL(`../ejemplos/${n}`, import.meta.url), "utf8"));

function dimensiones(ruta) {
  const b = readFileSync(ruta);
  return { w: b.readUInt32BE(16), h: b.readUInt32BE(20) };
}

test("historia y carrusel reales vía POST /render", { skip: omitir, timeout: 600_000 }, async () => {
  const media = mkdtempSync(join(tmpdir(), "render-real-"));
  let srv;
  try {
    const serveUrl = await empaquetar();
    srv = crearServidor({
      mediaRoot: media,
      renderizar: ({ guion, carpeta }) => renderizarGuion({ guion, serveUrl, carpeta }),
    });
    await new Promise((r) => srv.listen(0, "127.0.0.1", r));
    const url = `http://127.0.0.1:${srv.address().port}/render`;
    const pedir = (guion, destino) => fetch(url, { method: "POST", body: JSON.stringify({ guion, destino }) });

    const r = await pedir(ejemplo("historia-repetis-tareas.json"), "marketing/9/1");
    const cuerpo = await r.json();
    assert.equal(r.status, 200, JSON.stringify(cuerpo));
    assert.deepEqual(cuerpo.archivos, ["marketing/9/1/01.png", "marketing/9/1/02.png", "marketing/9/1/03.png", "marketing/9/1/stickers.txt"]);
    for (const a of cuerpo.archivos.slice(0, 3)) {
      assert.deepEqual(dimensiones(join(media, a)), { w: 1080, h: 1920 });
    }
    const st = readFileSync(join(media, "marketing/9/1/stickers.txt"), "utf8");
    assert.match(st, /Pantalla 1 de 3 \(01\.png\): Encuesta/);
    assert.match(st, /Pantalla 3 de 3 \(03\.png\): sin sticker/);

    const r2 = await pedir(ejemplo("carrusel-senales-web.json"), "marketing/10/1");
    const c2 = await r2.json();
    assert.equal(r2.status, 200, JSON.stringify(c2));
    assert.equal(c2.archivos.length, 6);
    assert.deepEqual(dimensiones(join(media, c2.archivos[0])), { w: 1080, h: 1350 });
    assert.equal(existsSync(join(media, "marketing/10/1/stickers.txt")), false);
  } finally {
    if (srv) {
      srv.closeAllConnections?.();
      await new Promise((r) => srv.close(r));
    }
    rmSync(media, { recursive: true, force: true });
  }
});
