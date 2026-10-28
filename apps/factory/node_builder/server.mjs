// Builder de la Fábrica (3.F4): compila plantillas copiadas en builds/ a pedido del worker.
// Sin dependencias (solo node:*). Corre en `node:22-slim` (apps/factory/compose.builder.yml),
// sin puertos publicados: el worker lo llama por la red interna en http://builder:8787.
//
//   GET  /health                           -> {"ok": true}
//   POST /build {"kind": "landing", "dir": "/app/builds/12-20260926-101500"}
//        header X-Builder-Token: <BUILDER_TOKEN>
//        -> 200 {"ok": true, "log": "..."} | 4xx/500 {"ok": false, "log": "..."}
//
// Corre `npm ci` + `npm run build|render` en `dir`, que tiene que estar dentro de BUILDS_ROOT.
// Sin BUILDER_TOKEN (o con otro) no compila nada: `npm` ejecuta lo que diga el package.json.
// Un build a la vez (cola en memoria).
import { spawn } from "node:child_process";
import { createHash, timingSafeEqual } from "node:crypto";
import { existsSync, realpathSync } from "node:fs";
import http from "node:http";
import path from "node:path";
import { pathToFileURL } from "node:url";

const SCRIPTS = { landing: "build", bot_whatsapp: "render", recepcionista: "render" };
const MAX_LOG = 8000;

function run(cmd, args, cwd, timeoutMs) {
  return new Promise((resolve) => {
    const env = { ...process.env, NEXT_TELEMETRY_DISABLED: "1" };
    delete env.CONTENT_PATH;
    delete env.BUILDER_TOKEN; // los scripts de npm no lo necesitan
    const child = spawn(cmd, args, { cwd, env });
    let log = `$ ${cmd} ${args.join(" ")}\n`;
    const add = (chunk) => {
      log = (log + chunk.toString()).slice(-MAX_LOG);
    };
    child.stdout.on("data", add);
    child.stderr.on("data", add);
    const timer = setTimeout(() => child.kill("SIGKILL"), timeoutMs);
    child.on("error", (err) => {
      clearTimeout(timer);
      resolve({ code: 1, log: log + String(err) });
    });
    child.on("close", (code) => {
      clearTimeout(timer);
      resolve({ code: code ?? 1, log });
    });
  });
}

async function npmBuild(kind, dir, timeoutMs) {
  let log = "";
  for (const args of [["ci", "--no-audit", "--no-fund", "--prefer-offline"], ["run", SCRIPTS[kind]]]) {
    const res = await run("npm", args, dir, timeoutMs);
    log = (log + res.log).slice(-MAX_LOG);
    if (res.code !== 0) return { ok: false, log };
  }
  return { ok: true, log };
}

/** Compara en tiempo constante (los hashes tienen siempre el mismo largo). */
export function tokenOk(received, expected) {
  if (!expected || typeof received !== "string" || !received) return false;
  const a = createHash("sha256").update(received).digest();
  const b = createHash("sha256").update(expected).digest();
  return timingSafeEqual(a, b);
}

function validate(body, buildsRoot) {
  if (!body || !Object.hasOwn(SCRIPTS, body.kind)) return "kind inválido";
  if (typeof body.dir !== "string" || !existsSync(body.dir)) return "dir no existe";
  const real = realpathSync(body.dir);
  if (!real.startsWith(buildsRoot + path.sep)) return `dir tiene que estar dentro de ${buildsRoot}`;
  if (!existsSync(path.join(real, "package.json"))) return "dir no tiene package.json";
  return null;
}

function send(res, status, data) {
  res.writeHead(status, { "content-type": "application/json" });
  res.end(JSON.stringify(data));
}

export function createBuilderServer({
  token = process.env.BUILDER_TOKEN || "",
  buildsRoot = path.resolve(process.env.BUILDS_ROOT || "/app/builds"),
  timeoutMs = Number(process.env.BUILD_TIMEOUT_MS || 10 * 60 * 1000),
  build = (kind, dir) => npmBuild(kind, dir, timeoutMs),
} = {}) {
  let queue = Promise.resolve();
  return http.createServer((req, res) => {
    if (req.method === "GET" && req.url === "/health") return send(res, 200, { ok: true });
    if (req.method !== "POST" || req.url !== "/build") return send(res, 404, { ok: false, log: "no existe" });
    if (!token) return send(res, 503, { ok: false, log: "falta BUILDER_TOKEN en el builder" });
    if (!tokenOk(req.headers["x-builder-token"], token)) {
      req.resume();
      return send(res, 401, { ok: false, log: "token inválido" });
    }
    let raw = "";
    req.on("data", (c) => {
      raw += c;
      if (raw.length > 10_000) req.destroy();
    });
    req.on("end", () => {
      let body;
      try {
        body = JSON.parse(raw);
      } catch {
        return send(res, 400, { ok: false, log: "JSON inválido" });
      }
      const error = validate(body, buildsRoot);
      if (error) return send(res, 400, { ok: false, log: error });
      const dir = realpathSync(body.dir);
      queue = queue.then(async () => {
        const result = await build(body.kind, dir);
        console.log(`${result.ok ? "OK" : "ERROR"} ${body.kind} ${dir}`);
        send(res, result.ok ? 200 : 500, result);
      });
    });
  });
}

if (import.meta.url === pathToFileURL(process.argv[1] || "").href) {
  const port = Number(process.env.PORT || 8787);
  const server = createBuilderServer();
  if (!process.env.BUILDER_TOKEN) console.warn("builder: falta BUILDER_TOKEN; /build va a responder 503");
  server.listen(port, () => console.log(`builder escuchando en :${port} (BUILDS_ROOT=${process.env.BUILDS_ROOT || "/app/builds"})`));
}
