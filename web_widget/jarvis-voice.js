/*!
 * Jarvis del Estudio — widget de voz (2.V4).
 *
 * Uso (sin build):
 *   <script src="https://jarvis.<dominio>/static/jarvis-voice.js"
 *           data-status-url="https://jarvis.<dominio>/voice/status" defer></script>
 *
 * Atributos opcionales del <script>:
 *   data-whatsapp-url  link de respaldo si /voice/status no responde
 *   data-css           URL del CSS ("false" para no inyectarlo; default: jarvis-voice.css al lado del .js)
 *   data-sdk-url       URL ESM del Vapi Web SDK (default: SDK_URL, versión fija)
 *
 * Flujo: consulta /voice/status → botón de voz, link a WhatsApp o nada (fail closed).
 * El SDK de Vapi se carga recién al tocar el botón, así el micrófono se pide en ese momento.
 * No hay claves en este archivo: la clave pública y el assistant id vienen de /voice/status.
 */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  } else {
    root.JarvisVoice = api;
    api.autoInit(root.document);
  }
})(typeof window !== "undefined" ? window : globalThis, function () {
  "use strict";

  // Versión fija del SDK (parte humana: verificar que existe y funciona antes de publicar).
  var SDK_VERSION = "2.3.8";
  var SDK_URL = "https://cdn.jsdelivr.net/npm/@vapi-ai/web@" + SDK_VERSION + "/+esm";

  var TEXT = {
    idle: "Hablar con el asistente",
    connecting: "Conectando…",
    in_call: "Cortar",
    ended: "Volver a llamar",
    error: "Reintentar",
    whatsapp: "Escribinos por WhatsApp",
    note: "Asistente automático · la conversación puede quedar grabada",
    status_connecting: "Conectando con el asistente. Si el navegador lo pide, permití el micrófono.",
    status_in_call: "En llamada. Hablá cuando quieras.",
    status_ended: "Llamada terminada. ¡Gracias!",
    status_error: "No pudimos conectar la llamada.",
    status_error_wa: "No pudimos conectar la llamada. Podés escribirnos por WhatsApp.",
  };

  // --- lógica pura -------------------------------------------------------------------

  function safeUrl(url) {
    if (typeof url !== "string" || !url) return "";
    return /^https:\/\//i.test(url.trim()) ? url.trim() : "";
  }

  /** Qué mostrar según la respuesta de /voice/status: {view: "voice"|"whatsapp"|"none", ...}. */
  function decideView(status, fallbackWhatsapp) {
    var wa = safeUrl(status && status.whatsapp_url) || safeUrl(fallbackWhatsapp);
    if (
      status &&
      status.enabled === true &&
      typeof status.public_key === "string" && status.public_key &&
      typeof status.assistant_id === "string" && status.assistant_id
    ) {
      return { view: "voice", publicKey: status.public_key, assistantId: status.assistant_id, whatsappUrl: wa };
    }
    if (wa) return { view: "whatsapp", whatsappUrl: wa };
    return { view: "none" };
  }

  /** Máquina de estados de la llamada. */
  var TRANSITIONS = {
    idle: { click: "connecting" },
    connecting: { "call-start": "in_call", "call-end": "ended", error: "error", click: "ended" },
    in_call: { "call-end": "ended", error: "error", click: "ended" },
    ended: { click: "connecting" },
    error: { click: "connecting", "call-end": "error" },
  };

  function nextState(state, event) {
    var t = TRANSITIONS[state];
    return (t && t[event]) || state;
  }

  async function fetchStatus(url, fetchFn) {
    if (!url || typeof fetchFn !== "function") return null;
    try {
      var resp = await fetchFn(url, { cache: "no-store", credentials: "omit" });
      if (!resp || !resp.ok) return null;
      return await resp.json();
    } catch (e) {
      return null;
    }
  }

  function vapiClass(mod) {
    if (typeof mod === "function") return mod;
    if (!mod) return null;
    var d = mod.default;
    if (d && typeof d.default === "function") return d.default; // interop CJS de jsdelivr
    if (typeof d === "function") return d;
    if (typeof mod.Vapi === "function") return mod.Vapi;
    return null;
  }

  /**
   * Controlador de la llamada. `loadSdk()` devuelve el módulo del SDK (se llama recién en el
   * primer click); `onChange(state)` recibe cada estado nuevo.
   */
  function createCall(opts) {
    var state = "idle";
    var vapi = null;

    function set(s) {
      if (s === state) return;
      state = s;
      if (opts.onChange) opts.onChange(state);
    }

    function on(event) {
      set(nextState(state, event));
    }

    var loading = null;

    function ensureVapi() {
      if (vapi) return Promise.resolve(vapi);
      if (!loading) {
        loading = Promise.resolve()
          .then(function () { return opts.loadSdk(); })
          .then(function (mod) {
            var Vapi = vapiClass(mod);
            if (!Vapi) throw new Error("SDK de Vapi inválido");
            vapi = new Vapi(opts.publicKey);
            vapi.on("call-start", function () { on("call-start"); });
            vapi.on("call-end", function () { on("call-end"); });
            vapi.on("error", function (e) {
              if (opts.onError) opts.onError(e);
              on("error");
            });
            return vapi;
          })
          .catch(function (e) {
            loading = null; // se puede reintentar la carga
            throw e;
          });
      }
      return loading;
    }

    async function click() {
      var prev = state;
      on("click");
      if (state === "connecting") {
        try {
          var v = await ensureVapi();
          if (state !== "connecting") return; // cortó mientras cargaba
          await v.start(opts.assistantId);
        } catch (e) {
          if (opts.onError) opts.onError(e);
          if (state === "connecting") set("error");
        }
      } else if ((prev === "in_call" || prev === "connecting") && vapi) {
        try { vapi.stop(); } catch (e) { /* ya terminó */ }
      }
    }

    return {
      click: click,
      get state() { return state; },
      get vapi() { return vapi; },
    };
  }

  // --- DOM ---------------------------------------------------------------------------

  function el(doc, tag, cls, text) {
    var n = doc.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    return n;
  }

  function whatsappLink(doc, url) {
    var a = el(doc, "a", "jv-btn jv-btn--wa", TEXT.whatsapp);
    a.setAttribute("href", url);
    a.setAttribute("target", "_blank");
    a.setAttribute("rel", "noopener noreferrer");
    return a;
  }

  /** Arma el widget en `doc.body` según `decision`. Devuelve {root, call} o null. */
  function render(doc, decision, loadSdk) {
    if (!decision || decision.view === "none") return null;
    var rootEl = el(doc, "div", "jv-root");
    rootEl.setAttribute("data-jv-view", decision.view);

    if (decision.view === "whatsapp") {
      rootEl.appendChild(whatsappLink(doc, decision.whatsappUrl));
      doc.body.appendChild(rootEl);
      return { root: rootEl, call: null };
    }

    var btn = el(doc, "button", "jv-btn jv-btn--voice", TEXT.idle);
    btn.setAttribute("type", "button");
    btn.setAttribute("data-jv-state", "idle");
    var live = el(doc, "p", "jv-status");
    live.setAttribute("role", "status");
    live.setAttribute("aria-live", "polite");
    var note = el(doc, "p", "jv-note", TEXT.note);
    var wa = null;

    var call = createCall({
      publicKey: decision.publicKey,
      assistantId: decision.assistantId,
      loadSdk: loadSdk,
      onError: function (e) {
        if (typeof console !== "undefined" && console.warn) console.warn("[jarvis-voice]", e);
      },
      onChange: function (state) {
        btn.setAttribute("data-jv-state", state);
        btn.textContent = TEXT[state];
        btn.setAttribute("aria-busy", state === "connecting" ? "true" : "false");
        if (state === "error") {
          live.textContent = decision.whatsappUrl ? TEXT.status_error_wa : TEXT.status_error;
          if (decision.whatsappUrl && !wa) {
            wa = whatsappLink(doc, decision.whatsappUrl);
            rootEl.appendChild(wa);
          }
        } else {
          live.textContent = state === "idle" ? "" : TEXT["status_" + state];
        }
      },
    });

    btn.addEventListener("click", function () { call.click(); });
    rootEl.appendChild(btn);
    rootEl.appendChild(note);
    rootEl.appendChild(live);
    doc.body.appendChild(rootEl);
    return { root: rootEl, call: call };
  }

  function defaultLoadSdk(url) {
    return function () {
      return import(url);
    };
  }

  function injectCss(doc, href) {
    if (!href || href === "false") return;
    var link = doc.createElement("link");
    link.setAttribute("rel", "stylesheet");
    link.setAttribute("href", href);
    (doc.head || doc.body).appendChild(link);
  }

  /** Arranca el widget. Todo inyectable para tests. */
  async function init(opts) {
    var doc = opts.document;
    var status = await fetchStatus(opts.statusUrl, opts.fetch);
    var decision = decideView(status, opts.whatsappUrl);
    if (decision.view !== "none") injectCss(doc, opts.cssUrl);
    return { decision: decision, widget: render(doc, decision, opts.loadSdk || defaultLoadSdk(opts.sdkUrl || SDK_URL)) };
  }

  function findScript(doc) {
    if (doc.currentScript) return doc.currentScript;
    var list = doc.querySelectorAll ? doc.querySelectorAll("script[data-status-url]") : [];
    return list.length ? list[list.length - 1] : null;
  }

  function autoInit(doc) {
    if (!doc) return;
    var script = findScript(doc);
    if (!script) return;
    var src = script.getAttribute("src") || "";
    var cssAttr = script.getAttribute("data-css");
    var cssUrl = cssAttr || (src ? new URL("jarvis-voice.css", new URL(src, doc.baseURI)).href : "");
    var opts = {
      document: doc,
      statusUrl: script.getAttribute("data-status-url"),
      whatsappUrl: script.getAttribute("data-whatsapp-url") || "",
      sdkUrl: script.getAttribute("data-sdk-url") || SDK_URL,
      cssUrl: cssUrl,
      fetch: typeof fetch === "function" ? fetch.bind(globalThis) : null,
    };
    var start = function () { init(opts); };
    if (doc.readyState === "loading") doc.addEventListener("DOMContentLoaded", start);
    else start();
  }

  return {
    SDK_VERSION: SDK_VERSION,
    SDK_URL: SDK_URL,
    TEXT: TEXT,
    decideView: decideView,
    nextState: nextState,
    fetchStatus: fetchStatus,
    vapiClass: vapiClass,
    createCall: createCall,
    render: render,
    init: init,
    autoInit: autoInit,
  };
});
