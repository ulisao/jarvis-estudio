// node --test apps/factory/node_builder/   (corre en el host: la imagen web no tiene Node)
import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { after, before, test } from "node:test";

import { createBuilderServer, tokenOk } from "./server.mjs";

const root = mkdtempSync(path.join(tmpdir(), "builds-"));
const dir = path.join(root, "12-20260926-101500");
mkdirSync(dir);
writeFileSync(path.join(dir, "package.json"), "{}");

const builds = [];
let base;
const server = createBuilderServer({
  token: "tok-del-builder",
  buildsRoot: root,
  build: async (kind, d) => {
    builds.push([kind, d]);
    return { ok: true, log: "OK" };
  },
});

before(async () => {
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

function post(body, headers = {}) {
  return fetch(`${base}/build`, {
    method: "POST",
    headers: { "content-type": "application/json", ...headers },
    body: JSON.stringify(body),
  });
}

test("health no pide token", async () => {
  assert.equal((await fetch(`${base}/health`)).status, 200);
});

test("sin token o con otro: 401 y no compila", async () => {
  assert.equal((await post({ kind: "landing", dir })).status, 401);
  assert.equal((await post({ kind: "landing", dir }, { "x-builder-token": "otro" })).status, 401);
  assert.deepEqual(builds, []);
});

test("con el token compila", async () => {
  const res = await post({ kind: "landing", dir }, { "x-builder-token": "tok-del-builder" });
  assert.equal(res.status, 200);
  assert.deepEqual(builds.at(-1), ["landing", dir]);
});

test("con el token sigue validando la carpeta", async () => {
  const res = await post({ kind: "landing", dir: tmpdir() }, { "x-builder-token": "tok-del-builder" });
  assert.equal(res.status, 400);
});

test("sin BUILDER_TOKEN configurado no compila nunca", async () => {
  const sinToken = createBuilderServer({ token: "", buildsRoot: root, build: async () => ({ ok: true, log: "" }) });
  await new Promise((resolve) => sinToken.listen(0, "127.0.0.1", resolve));
  const res = await fetch(`http://127.0.0.1:${sinToken.address().port}/build`, { method: "POST", body: "{}" });
  assert.equal(res.status, 503);
  sinToken.close();
});

test("tokenOk", () => {
  assert.equal(tokenOk("a", "a"), true);
  assert.equal(tokenOk("a", "b"), false);
  assert.equal(tokenOk("", ""), false);
  assert.equal(tokenOk(undefined, "a"), false);
});
