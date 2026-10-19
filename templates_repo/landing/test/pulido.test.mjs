// Fase 6.F4: las grillas dependen de la cantidad de ítems (data-n) y el CSS cubre 4 → 2x2 / 4 en fila y 5 → 3+2 centrado.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const css = readFileSync("app/globals.css", "utf8");

test("las listas de servicios, galería y reseñas exponen data-n", () => {
  assert.match(readFileSync("app/components/Servicios.js", "utf8"), /data-n=\{v\.servicios\.length\}/);
  assert.match(readFileSync("app/components/Galeria.js", "utf8"), /data-n=\{v\.galeria\.length\}/);
  assert.match(readFileSync("app/components/Resenas.js", "utf8"), /data-n=\{v\.resenas\.length\}/);
});

test("CSS: grillas flex centradas y reglas para 4 ítems (2x2 y 4 en fila)", () => {
  assert.match(css, /justify-content: center;/);
  assert.match(css, /\.servicios\[data-n="4"\] > li/);
  assert.match(css, /\.galeria\[data-n="4"\] > li/);
  assert.match(css, /\(100% - 3 \* var\(--g\)\) \/ 4/);
  assert.match(css, /\(100% - 2 \* var\(--g\)\) \/ 3/);
});

test("CSS: Sobre nosotros con foto centra título y texto juntos (sin fila que estire el hueco)", () => {
  assert.match(css, /grid-template-areas: "\. foto" "cab foto" "txt foto" "\. foto";/);
  assert.match(css, /grid-template-rows: 1fr auto auto 1fr;/);
});
