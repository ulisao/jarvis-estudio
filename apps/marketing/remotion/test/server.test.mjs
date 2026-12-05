import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { crearServidor, errorDestino } from "../server.mjs";
import { prepararGrabaciones } from "../scripts/renderizar.mjs";

const leer = (n) => JSON.parse(readFileSync(new URL(`../ejemplos/${n}`, import.meta.url), "utf8"));
const historia = () => leer("historia-repetis-tareas.json");

async function levantar(opciones) {
  const media = mkdtempSync(join(tmpdir(), "render-test-"));
  const srv = crearServidor({ mediaRoot: media, ...opciones });
  await new Promise((r) => srv.listen(0, "127.0.0.1", r));
  const base = `http://127.0.0.1:${srv.address().port}`;
  const cerrar = async () => {
    srv.closeAllConnections?.();
    await new Promise((r) => srv.close(r));
    rmSync(media, { recursive: true, force: true });
  };
  const post = (cuerpo, crudo) =>
    fetch(`${base}/render`, { method: "POST", body: crudo ?? JSON.stringify(cuerpo) });
  return { media, base, cerrar, post };
}

test("healthz: 200 listo, 503 mientras inicia", async () => {
  let listo = false;
  const s = await levantar({ renderizar: async () => [], listo: () => listo });
  try {
    assert.equal((await fetch(`${s.base}/healthz`)).status, 503);
    listo = true;
    const r = await fetch(`${s.base}/healthz`);
    assert.equal(r.status, 200);
    assert.deepEqual(await r.json(), { status: "ok" });
  } finally {
    await s.cerrar();
  }
});

test("guion inválido: 400 con errores y sin renderizar", async () => {
  let llamadas = 0;
  const s = await levantar({ renderizar: async () => (llamadas++, []) });
  try {
    const g = historia();
    g.escenas[0].duracion_s = 5;
    const r = await s.post({ guion: g, destino: "marketing/1/1" });
    assert.equal(r.status, 400);
    const { errores } = await r.json();
    assert.ok(errores.some((e) => e.includes("duracion_s")), JSON.stringify(errores));
    assert.equal(llamadas, 0);
    assert.equal((await s.post(null, "no es json")).status, 400);
  } finally {
    await s.cerrar();
  }
});

test("destino con .. o absoluto: 400", async () => {
  let llamadas = 0;
  const s = await levantar({ renderizar: async () => (llamadas++, []) });
  try {
    for (const destino of ["../fuera", "a/../../b", "/etc", "\\x", "C:/x", "", "a//b", 5, "a b"]) {
      const r = await s.post({ guion: historia(), destino });
      assert.equal(r.status, 400, `destino ${JSON.stringify(destino)}`);
      assert.ok((await r.json()).errores[0].startsWith("destino"));
    }
    assert.equal(llamadas, 0);
    assert.equal(errorDestino("marketing/12/1"), null);
  } finally {
    await s.cerrar();
  }
});

test("cola: uno a la vez, 3 esperando, el siguiente recibe 429", async () => {
  let enCurso = 0;
  let maximo = 0;
  const liberar = [];
  const renderizar = () =>
    new Promise((resolver) => {
      enCurso++;
      maximo = Math.max(maximo, enCurso);
      liberar.push(() => {
        enCurso--;
        resolver(["01.png"]);
      });
    });
  const s = await levantar({ renderizar, colaMax: 3 });
  try {
    const pend = [];
    for (let i = 0; i < 4; i++) {
      pend.push(s.post({ guion: historia(), destino: `marketing/${i}/1` }));
      await new Promise((r) => setTimeout(r, 60));
    }
    const r5 = await s.post({ guion: historia(), destino: "marketing/5/1" });
    assert.equal(r5.status, 429);
    assert.match((await r5.json()).error, /cola llena/);
    for (let i = 0; i < 4; i++) {
      while (liberar.length === 0) await new Promise((r) => setTimeout(r, 20));
      liberar.shift()();
      await new Promise((r) => setTimeout(r, 20));
    }
    const resp = await Promise.all(pend);
    assert.deepEqual(resp.map((r) => r.status), [200, 200, 200, 200]);
    assert.equal(maximo, 1);
  } finally {
    await s.cerrar();
  }
});

test("200: archivos relativos a MEDIA_ROOT", async () => {
  const s = await levantar({ renderizar: async () => ["01.png", "stickers.txt"] });
  try {
    const r = await s.post({ guion: historia(), destino: "marketing/7/1" });
    assert.equal(r.status, 200);
    assert.deepEqual((await r.json()).archivos, ["marketing/7/1/01.png", "marketing/7/1/stickers.txt"]);
  } finally {
    await s.cerrar();
  }
});

test("error del render: 500 y la cola sigue viva", async () => {
  let n = 0;
  const s = await levantar({
    renderizar: async () => {
      if (n++ === 0) throw new Error("chrome murió");
      return ["01.png"];
    },
  });
  try {
    const r1 = await s.post({ guion: historia(), destino: "marketing/1/1" });
    assert.equal(r1.status, 500);
    assert.match((await r1.json()).error, /chrome murió/);
    assert.equal((await s.post({ guion: historia(), destino: "marketing/1/1" })).status, 200);
  } finally {
    await s.cerrar();
  }
});

const reelConGrabacion = (nombre = "grabacion.mp4") => {
  const g = leer("reel-demo-whatsapp.json");
  g.escenas[3] = { componente: "captura", video: nombre, texto: "Demo", duracion_s: 6, subtitulo: "Demo" };
  return g;
};

test("grabación referida y no subida: 400 sin renderizar", async () => {
  let llamadas = 0;
  const s = await levantar({ renderizar: async () => (llamadas++, []) });
  try {
    const r = await s.post({ guion: reelConGrabacion(), destino: "marketing/5/1" });
    assert.equal(r.status, 400);
    assert.ok((await r.json()).errores.some((e) => e.includes("grabacion.mp4")));
    assert.equal(llamadas, 0);
  } finally {
    await s.cerrar();
  }
});

test("grabación subida en la carpeta de la pieza: se renderiza", async () => {
  const s = await levantar({ renderizar: async () => ["reel.mp4"] });
  try {
    mkdirSync(join(s.media, "marketing", "5"), { recursive: true });
    writeFileSync(join(s.media, "marketing", "5", "grabacion.mp4"), "x");
    const r = await s.post({ guion: reelConGrabacion(), destino: "marketing/5/1" });
    assert.equal(r.status, 200);
    // La grabación es de otra pieza: no sirve.
    assert.equal((await s.post({ guion: reelConGrabacion(), destino: "marketing/6/1" })).status, 400);
    // Otra extensión que la subida: tampoco.
    assert.equal((await s.post({ guion: reelConGrabacion("grabacion.mov"), destino: "marketing/5/1" })).status, 400);
  } finally {
    await s.cerrar();
  }
});

test("prepararGrabaciones: copia al bundle, reescribe el guion y limpia", () => {
  const media = mkdtempSync(join(tmpdir(), "grab-"));
  const bundle = mkdtempSync(join(tmpdir(), "bundle-"));
  try {
    mkdirSync(join(media, "marketing", "5", "2"), { recursive: true });
    writeFileSync(join(media, "marketing", "5", "grabacion.mp4"), "video");
    const original = reelConGrabacion();
    const { guion, limpiar } = prepararGrabaciones(original, {
      serveUrl: bundle,
      carpeta: join(media, "marketing", "5", "2"),
    });
    const ruta = guion.escenas[3].video;
    assert.match(ruta, /^grabaciones\/[^/]+\/grabacion\.mp4$/);
    assert.equal(readFileSync(join(bundle, "public", ruta), "utf8"), "video");
    assert.equal(original.escenas[3].video, "grabacion.mp4");
    assert.equal(guion.escenas[0].componente, original.escenas[0].componente);
    limpiar();
    assert.ok(!existsSync(join(bundle, "public", ruta)));
  } finally {
    rmSync(media, { recursive: true, force: true });
    rmSync(bundle, { recursive: true, force: true });
  }
});

test("prepararGrabaciones: sin grabación devuelve el mismo guion", () => {
  const g = leer("reel-demo-whatsapp.json");
  const r = prepararGrabaciones(g, { serveUrl: "/no/existe", carpeta: "/no/existe/1/1" });
  assert.equal(r.guion, g);
});

test("destino fuera de marketing/<pieza>/<version>: 400", async () => {
  let llamadas = 0;
  const s = await levantar({ renderizar: async () => (llamadas++, []) });
  try {
    for (const destino of ["leads/x", "marketing/x/1", "marketing/1", "marketing/1/1/2", "marketing/1/v1", "otro/1/1"]) {
      const r = await s.post({ guion: historia(), destino });
      assert.equal(r.status, 400, `destino ${JSON.stringify(destino)}`);
      assert.ok((await r.json()).errores[0].startsWith("destino"));
    }
    assert.equal(llamadas, 0);
    assert.equal(errorDestino("marketing/12/3"), null);
  } finally {
    await s.cerrar();
  }
});
