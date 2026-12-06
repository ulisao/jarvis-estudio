---
version: alpha
name: Baretta · Estudio de software
description: Sistema visual de estudiobaretta para web y redes. Tokens tomados del CSS de estudiobaretta.com.ar y del feed de @estudiobaretta (2026-12-05).
colors:
  ink: "#09090c"       # canvas principal, casi negro
  ink-2: "#0e0e13"     # superficie 1
  ink-3: "#16161d"     # superficie 2 (tarjetas, burbujas de chat)
  ink-4: "#1e1e27"     # superficie 3 (hover)
  line: "#23232b"      # bordes hairline
  line-2: "#35353f"    # bordes marcados
  bone: "#eeebe5"      # texto principal y botón primario (no blanco puro)
  ash: "#a4a1ab"       # texto secundario
  smoke: "#696772"     # texto terciario, labels mono
  spectrum:            # SOLO en el anillo del logo, la esfera de Ulisao y degradés de fondo
    cyan: "#7fe6ff"
    violet: "#9d82ff"
    rose: "#ff8cc6"
    amber: "#ffbd7f"
  live: "#86e3a9"      # punto "en línea"
  warn: "#ffcf7a"
gradients:
  spec: "conic-gradient(from 210deg, #7fe6ff, #9d82ff, #ff8cc6, #ffbd7f, #7fe6ff)"
  post-bg: "ink + manchas difusas violeta (#9d82ff) y rosa/ámbar a baja opacidad, tipo aurora"
typography:
  sans:
    fontFamily: Instrument Sans
    weights: [400, 500]
  serif:
    fontFamily: Instrument Serif   # SIEMPRE en itálica, para la palabra/frase de énfasis
  mono:
    fontFamily: IBM Plex Mono      # labels, kickers, metadatos, numeración
  h1:   { fontFamily: Instrument Sans, fontSize: "clamp(44px,5.5vw,80px)", fontWeight: 500, lineHeight: 0.98, letterSpacing: -0.045em }
  h2:   { fontFamily: Instrument Sans, fontSize: "clamp(34px,4.3vw,58px)", fontWeight: 500, lineHeight: 1.02, letterSpacing: -0.035em }
  h3:   { fontFamily: Instrument Sans, fontSize: "clamp(21px,2vw,26px)", fontWeight: 500 }
  mega: { fontFamily: Instrument Sans, fontSize: "clamp(60px,14vw,200px)" }
  emphasis: { fontFamily: Instrument Serif, fontStyle: italic, fontWeight: 400, size: "1.08 × el título que la contiene" }
  lead: { fontSize: "clamp(18px,1.45vw,21px)" }
  body: { fontFamily: Instrument Sans, fontSize: 17px, fontWeight: 400, lineHeight: 1.55 }
  label: { fontFamily: IBM Plex Mono, fontSize: 12px, textTransform: uppercase, letterSpacing: 0.12em }
rounded:
  sm: 6px    # botones
  md: 12px   # burbujas, tarjetas chicas
  lg: 20px   # tarjetas grandes
  pill: 999px # chips de estado ("EN LÍNEA")
spacing:
  wrap: 1240px
  gutter: "clamp(16px,4vw,48px)"
  post-margin: 56px   # en 1080 px de ancho
motion:
  signature:
    duration: 900ms
    timingFunction: cubic-bezier(0.19, 1, 0.22, 1)
---

## Overview
Baretta es un estudio de software de una persona "aumentado" con IA, en Marcos Juárez (Córdoba): webs y tiendas, bots de WhatsApp, software a medida y asistentes con IA para comercios y pymes de la zona. Promesa: "Software *a medida*, hecho *a la vuelta* de tu negocio." La estética es oscura, técnica y editorial: casi negro cálido, texto hueso, sans grande y apretada mezclada con serif itálica, labels en mono como de terminal, y un único toque de color en forma de espectro (cyan→violeta→rosa→ámbar). Tiene que sentirse cercano (te atiende Ulises, va a tu local) y sólido (presupuesto cerrado, todo revisado).

## Colors
- 85–90% `ink` y sus superficies, texto en `bone`, secundarios en `ash`/`smoke`.
- El espectro NO es color de UI: no se usa en botones, textos de párrafo ni íconos. Vive en el anillo del logo, la esfera de Ulisao, y en los fondos de posts como aurora difusa (violeta dominante, rosa/ámbar en una esquina).
- Excepción en posts: una frase de apoyo puede ir con degradé lineal violeta→rosa→ámbar sobre el texto (como "Una buena solución empieza por entender el problema").
- Botón primario: fondo `bone`, texto `ink`, radio 6 px, con un cuadradito `ink` y flecha →. Secundario: borde `line-2`, texto `bone`, fondo transparente.

## Typography
- Títulos en Instrument Sans 500 con tracking muy negativo (−0.035 a −0.045 em) e interlineado ~1.
- Firma de la marca: dentro del título, 1–3 palabras en Instrument Serif itálica ("a medida", "a la vuelta", "aumentado.", "las consultas no."). Una por título, nunca en todo.
- Kickers y metadatos en IBM Plex Mono mayúsculas, chicos y en `smoke`, a veces entre corchetes: `[ AUTOMATIZACIÓN ]`, `ESTUDIO DE SOFTWARE · MARCOS JUÁREZ, CÓRDOBA`, `03:00 · LOCAL CERRADO`.
- Posts 1080×1350: título 96–120 px, texto de apoyo mono 22–26 px.

## Layout
- Web: contenedor de 1240 px, alineado a la izquierda, hero en dos columnas (texto + Ulisao), mucho aire.
- Posts (4:5, carruseles de 5–7 slides) con una grilla fija:
  - Arriba izquierda: kicker mono `[ TEMA ]`; arriba derecha: numeración mono `01 / 05`.
  - Centro-alto: título grande, alineado a la izquierda.
  - Abajo: línea hairline, texto de apoyo mono, `deslizá →` a la izquierda y logo (anillo espectro + "Baretta") a la derecha.
- Slide 1 = pregunta o gancho ("¿Esto lo tenés que hacer vos?", "5 señales de que falta una web"). Último = acción ("Hablar con Ulisao", link a la web).

## Elevation & Depth
Sin sombras. La profundidad viene de capas de `ink-2/3/4`, bordes hairline `line` y el brillo del espectro (esfera de partículas, aurora). Nada de sombras difusas ni glassmorphism fuerte.

## Shapes
Radios chicos y consistentes: 6 px botones, 12 px burbujas, 20 px tarjetas, píldora solo en chips de estado. El anillo del logo es la única forma circular protagonista.

## Motion & Micro-interaction
Easing firma `cubic-bezier(0.19,1,0.22,1)` 0.8–1 s. Momentos: entrada escalonada del título, esfera de Ulisao viva, cinta (marquee) de tecnologías, burbujas de chat que aparecen como si escribieran. En reels: texto que entra palabra por palabra y la palabra serif al final. Respetar `prefers-reduced-motion`.

## Voice & Content Strategy
Español rioplatense con voseo, primera persona del singular ("lo diseño, lo programo y lo mantengo yo", "si algo falla, voy a tu local"). Frases cortas, coloquiales y concretas ("Yo me entero al toque", "¿Arrancamos?"). Preguntas directas al comerciante como gancho. Honestidad explícita: Ulisao "no es una persona y no cierra presupuestos"; precios publicados en pesos con fecha. Ejemplos de comercios reales de la zona (rotisería, cancha, hamburguesería). Nada de "soluciones integrales" ni "llevá tu negocio al siguiente nivel". Nunca inventar números ni testimonios.
- Pilares de contenido: quién está detrás (Ulises), automatización ("¿esto lo tenés que hacer vos?"), señales para el comercio ("5 señales de que falta una web"), proceso (Charla → Propuesta → Construcción → Entrega y soporte; "¿qué pasa después del mensaje?"), Ulisao 24/7 ("Tu negocio cierra, *las consultas no.*"), trabajos reales (Friese, CanchaClick, Humo Burger, Centro Universitario MJ, Reclamos urbanos, Monitor de precios, Simulador de inversiones), precios claros.
- Prueba de confianza recurrente: "Atención presencial · Presupuesto cerrado · Cada entrega, revisada por mí".

## Components
- Logo: anillo con el degradé `spec` + "Baretta" en Instrument Sans 500. En posts siempre abajo a la derecha (o arriba a la izquierda en portadas de reel).
- Botones: "Hablar con Ulisao" (primario hueso + flecha) y "Escribir por WhatsApp" (secundario con borde).
- Chip de estado: píldora con punto `live` + "EN LÍNEA" en mono.
- Burbuja de chat Ulisao: pregunta del cliente en `bone` sobre `ink-3`, respuesta de Ulisao en `ink-3` con texto `bone`; título mono "ASÍ ATIENDE ULISAO".
- Fila de 3 puntos de confianza en mono con viñeta.
- Cinta de tecnologías: Python, Django, Node.js, React, Next.js, PostgreSQL, Docker, Cloudflare, Mercado Pago, WhatsApp Business, n8n, Claude API.
- Tarjeta de persona (slide "¿quién está detrás?"): nombre en sans, bio en mono, foto con radio 12 px a la derecha.
- Tarjeta de trabajo (cliente + qué se hizo) y tarjeta de plan (Presencia / Atención / A medida).

## Do's and Don'ts
- Do: un gancho por slide en sans grande; la palabra clave en serif itálica; kicker y numeración mono; fondo oscuro con aurora violeta; fotos reales de Ulises y de trabajos.
- Do: mantener la misma grilla en toda la serie para que el feed se lea como un sistema.
- Don't: usar el espectro en botones o textos largos; blanco puro `#fff`; sombras difusas; íconos en cuadraditos; emojis como íconos; todo centrado; más de una palabra serif por título; texto dentro de imágenes generadas por IA.
- Don't: Inter, Poppins o Montserrat; la marca es Instrument Sans + Instrument Serif + IBM Plex Mono.
