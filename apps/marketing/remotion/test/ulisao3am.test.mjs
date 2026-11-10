import test from "node:test";
import assert from "node:assert/strict";
import { CHAT, FPS, framesDelReel, lineaChat } from "../src/piezas/ulisao3am/guion.ts";

test("the reel stays within the 15-30 s the piece asks for", () => {
  const segundos = framesDelReel() / FPS;
  assert.ok(segundos >= 15 && segundos <= 30, `dura ${segundos} s`);
});

test("chat steps follow one another without overlapping", () => {
  const { pasos, total } = lineaChat();
  assert.equal(pasos.length, CHAT.length);
  pasos.forEach((p, i) => {
    assert.ok(p.visible >= p.desde);
    if (i > 0) assert.ok(p.desde >= pasos[i - 1].visible);
  });
  assert.ok(pasos.at(-1).visible < total);
});
