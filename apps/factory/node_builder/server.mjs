// Builder de la Fábrica (3.F4): compila plantillas copiadas en builds/ a pedido del worker.
// Sin dependencias (solo node:*). Corre en `node:22-slim` (apps/factory/compose.builder.yml),
// sin puertos publicados: el worker lo llama por la red interna en http://builder:8787.
//
//   GET  /health                           -> {"ok": true}
//   POST /build {"kind": "landing", "dir": "/app/builds/12-20260926-101500"}
//        -> 200 {"ok": true, "log": "..."} | 4xx/500 {"ok": false, "log": "..."}
//
// Corre `npm ci` + `npm run build|render` en `dir`, que tiene que estar dentro de BUILDS_ROOT.
// Un build a la vez (cola en memoria).
import { spawn } from "node:child_process";
import { existsSync, realpathSync } from "node:fs";
import http from "node:http";
import path from "node:path";

const PORT = Number(process.env.PORT || 8787);
const BUILDS_ROOT = path.resolve(process.env.BUILDS_ROOT || "/app/builds");
const TIMEOUT_MS = Number(process.env.BUILD_TIMEOUT_MS || 10 * 60 * 1000);
const SCRIPTS = { landing: "build", bot_whatsapp: "render", recepcionista: "render" };
const MAX_LOG = 8000;

function run(cmd, args, cwd) {
  return new Promise((resolve) => {
    const env = { ...process.env, NEXT_TELEMETRY_DISABLED: "1" };
    delete env.CONTENT_PATH;
    const child = spawn(cmd, args, { cwd, env });
    let log = `$ ${cmd} ${args.join(" ")}\n`;
    const add = (chunk) => {
      log = (log + chunk.toString()).slice(-MAX_LOG);
    };
    child.stdout.on("data", add);
    child.stderr.on("data", add);
    const timer = setTimeout(() => child.kill("SIGKILL"), TIMEOUT_MS);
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

let queue = Promise.resolve();

async function build(kind, dir) {
  let log = "";
  for (const args of [["ci", "--no-audit", "--no-fund", "--prefer-offline"], ["run", SCRIPTS[kind]]]) {
    const res = await run("npm", args, dir);
    log = (log + res.log).slice(-MAX_LOG);
    if (res.code !== 0) return { ok: false, log };
  }
  return { ok: true, log };
}

function validate(body) {
  if (!body || !Object.hasOwn(SCRIPTS, body.kind)) return "kind inválido";
  if (typeof body.dir !== "string" || !existsSync(body.dir)) return "dir no existe";
  const real = realpathSync(body.dir);
  if (!real.startsWith(BUILDS_ROOT + path.sep)) return `dir tiene que estar dentro de ${BUILDS_ROOT}`;
  if (!existsSync(path.join(real, "package.json"))) return "dir no tiene package.json";
  return null;
}

function send(res, status, data) {
  res.writeHead(status, { "content-type": "application/json" });
  res.end(JSON.stringify(data));
}

const server = http.createServer((req, res) => {
  if (req.method === "GET" && req.url === "/health") return send(res, 200, { ok: true });
  if (req.method !== "POST" || req.url !== "/build") return send(res, 404, { ok: false, log: "no existe" });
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
    const error = validate(body);
    if (error) return send(res, 400, { ok: false, log: error });
    const dir = realpathSync(body.dir);
    queue = queue.then(async () => {
      const result = await build(body.kind, dir);
      console.log(`${result.ok ? "OK" : "ERROR"} ${body.kind} ${dir}`);
      send(res, result.ok ? 200 : 500, result);
    });
  });
});

server.listen(PORT, () => console.log(`builder escuchando en :${PORT} (BUILDS_ROOT=${BUILDS_ROOT})`));
