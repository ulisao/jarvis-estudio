#!/usr/bin/env node
// `npm run validate` (corre solo antes de `npm run build`). Sale con código 1 si content.json es inválido.
import path from "node:path";
import { findCompletar, loadContent } from "../lib/content.mjs";

try {
  const { data, file, isExample } = loadContent();
  const nombre = path.relative(process.cwd(), file) || file;
  if (isExample) {
    console.warn(
      "AVISO: no hay content.json; se usa content.example.json (comercio ficticio). " +
        "Para un cliente, copiá su content.json a la raíz de la plantilla o usá CONTENT_PATH.",
    );
  }
  const pendientes = findCompletar(data);
  if (pendientes.length) {
    console.warn(`AVISO: ${pendientes.length} campo(s) con [COMPLETAR]: ${pendientes.join(", ")}`);
  }
  console.log(`OK: ${nombre} cumple schema.json`);
} catch (err) {
  console.error(`ERROR: ${err.message}`);
  process.exit(1);
}
