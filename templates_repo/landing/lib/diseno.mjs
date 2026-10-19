// Variantes de diseño, alias de rubro, fotos de stock y galería. Puro, sin dependencias.

export const RUBROS = [
  "gastronomia",
  "ropa",
  "cosmetica",
  "gimnasio",
  "abogados",
  "inmobiliaria",
  "arquitectura",
  "tiendas",
  "generico",
  // Claves viejas: siguen resolviendo para que los leads existentes no cambien de rubro.
  "ferreteria",
  "estetica",
  "veterinaria",
  "taller",
];

/** Los 6 temas visuales (inspo/ESTILOS.md). schema.json tiene el mismo enum; un test los cruza. */
export const TEMAS = ["oscuro", "editorial", "calido", "color", "profesional", "tipografico"];

/** Valores permitidos de `diseno` (schema.json tiene los mismos enums; un test los cruza). */
export const DISENO_ENUMS = {
  tema: TEMAS,
  hero: ["foto", "dividido", "tipografico"],
  servicios: ["tarjetas", "lista", "grilla_iconos"],
  tipografia: ["moderna", "clasica", "calida", "industrial"],
  estilo: ["claro", "oscuro", "calido"],
};

/** Tema por defecto de cada rubro cuando `diseno.tema` falta o es inválido. */
export const TEMA_POR_RUBRO = {
  gastronomia: "calido",
  ropa: "editorial",
  cosmetica: "editorial",
  gimnasio: "oscuro",
  abogados: "profesional",
  inmobiliaria: "profesional",
  arquitectura: "tipografico",
  tiendas: "color",
  generico: "profesional",
  ferreteria: "profesional",
  estetica: "editorial",
  veterinaria: "calido",
  taller: "oscuro",
};

/** Forma del hero y de los servicios de cada tema (overrides `hero`/`servicios` las pisan). */
export const TEMA_FORMAS = {
  oscuro: { hero: "foto", servicios: "tarjetas" },
  editorial: { hero: "foto", servicios: "lista" },
  calido: { hero: "dividido", servicios: "tarjetas" },
  color: { hero: "tipografico", servicios: "grilla_iconos" },
  profesional: { hero: "dividido", servicios: "grilla_iconos" },
  tipografico: { hero: "tipografico", servicios: "lista" },
};

// Orden importa: el primero que coincide gana. Se evalúa sobre el rubro sin tildes y en minúsculas.
const ALIAS = [
  ["veterinaria", /veterinari|mascota|forrajeri|pet ?shop|petshop|animales/],
  ["cosmetica", /cosmetic|perfumer|maquillaje|skincare|skin care|dermocosmet/],
  ["estetica", /estetic|peluquer|barberi|\bspa\b|belleza|manicur|unas|\bsalon\b|cosmetolog|depilacion/],
  ["abogados", /abogad|estudio juridic|juridic|\blegal|escriban|notari/],
  ["arquitectura", /arquitect|construct|interiorismo|diseno de interiores|paisajis/],
  ["ferreteria", /ferreter|corralon|materiales|herramienta|pintureri|sanitari|bulonera|electricidad|construccion/],
  ["gimnasio", /gimnasi|\bgym\b|fitness|crossfit|pilates|\byoga\b|entrenamiento|musculacion/],
  ["inmobiliaria", /inmobiliari|bienes raices|propiedades|alquileres|consorcio|corredor inmobiliario/],
  ["taller", /taller|mecani|automotor|gomeri|lubricentro|chapa y pintura|repuestos|\bauto(s|movil)?\b|\bmotos?\b/],
  ["ropa", /\bropa\b|indumentaria|boutique|calzado|zapateri|\bmoda\b|lenceri|vestimenta|tienda de ropa/],
  ["tiendas", /bazar|suplement|regaler|muebler|\bdeco|librer|juguet/],
  [
    "gastronomia",
    /panaderi|confiteri|pasteleri|restaurant|\bresto\b|cafe|cafeteri|\bbar\b|rotiseri|heladeri|pizzeri|parrilla|comida|gastronomi|carniceri|fiambreri|catering|sandwicheri|hamburgueseri|dulces/,
  ],
];

const sinTildes = (s) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();

/** "Panadería y confitería" -> "gastronomia". Desconocido, vacío o [COMPLETAR] -> "generico". */
export function resolveRubro(rubro) {
  if (typeof rubro !== "string" || !rubro.trim() || rubro.trim() === "[COMPLETAR]") return "generico";
  const norm = sinTildes(rubro);
  for (const [clave, re] of ALIAS) if (re.test(norm)) return clave;
  return "generico";
}

/**
 * `tema` manda (inválido o ausente: el del rubro). `hero` y `servicios` salen del tema salvo override.
 * `tipografia` y `estilo` son solo overrides: null = los define el tema.
 */
export function resolveDiseno(diseno, rubroKey) {
  const valido = (k) => (diseno && DISENO_ENUMS[k].includes(diseno[k]) ? diseno[k] : null);
  const tema = valido("tema") || TEMA_POR_RUBRO[rubroKey] || TEMA_POR_RUBRO.generico;
  return {
    tema,
    hero: valido("hero") || TEMA_FORMAS[tema].hero,
    servicios: valido("servicios") || TEMA_FORMAS[tema].servicios,
    tipografia: valido("tipografia"),
    estilo: valido("estilo"),
  };
}

// Fotos de stock (public/fotos/<rubro>/): hero 1600x900, galería 800x600. Licencias en public/fotos/CREDITOS.md.
export const HERO_SIZE = { width: 1600, height: 900 };
export const GALERIA_SIZE = { width: 800, height: 600 };

const ALTS = {
  gastronomia: ["Panes rústicos en estantes de madera", "Baguettes recién horneadas", "Vidriera de una panadería con panes"],
  ropa: ["Ropa y calzado en una boutique", "Prendas de colores en percheros", "Camisas claras en percheros"],
  ferreteria: ["Bulones y tuercas en cajones", "Herramientas variadas", "Mangos de herramientas en fila"],
  estetica: ["Salón de belleza con camillas", "Sesión de maquillaje en un salón", "Peluquero trabajando con un cliente"],
  veterinaria: ["Veterinario revisando a un perro", "Veterinario atendiendo a un perro", "Gatito en una consulta veterinaria"],
  inmobiliaria: ["Casa de dos pisos con cielo azul", "Casa moderna de madera", "Fachada de una casa"],
  gimnasio: ["Barra y pesa rusa en el piso del gimnasio", "Rack de pesas rusas", "Sala de entrenamiento con luz azul"],
  taller: ["Autos en un taller mecánico", "Mecánico trabajando en un motor", "Mecánicos en el taller"],
  generico: ["Cartel de abierto en la puerta de un local", "Cartel de bienvenida en un comercio", "Cartel de madera de abierto"],
};

// Juegos de fotos que existen en public/fotos/. Los rubros nuevos sin juego propio usan el más cercano
// (la tarea 6.F2 agrega juegos propios y actualiza esta tabla).
export const JUEGO_DE_FOTOS = {
  gastronomia: "gastronomia",
  ropa: "ropa",
  cosmetica: "estetica",
  gimnasio: "gimnasio",
  abogados: "generico",
  inmobiliaria: "inmobiliaria",
  arquitectura: "inmobiliaria",
  tiendas: "ropa",
  generico: "generico",
  ferreteria: "ferreteria",
  estetica: "estetica",
  veterinaria: "veterinaria",
  taller: "taller",
};

export function fotosDeRubro(rubroKey) {
  const clave = JUEGO_DE_FOTOS[rubroKey] || "generico";
  return {
    hero: { src: `/fotos/${clave}/hero.webp`, alt: "", ...HERO_SIZE },
    galeria: ALTS[clave].map((alt, i) => ({ src: `/fotos/${clave}/${i + 1}.webp`, alt, ...GALERIA_SIZE })),
  };
}

/** Galería propia si hay; omitida -> fotos del rubro; `[]` explícito -> sin galería. */
export function resolveGaleria(galeria, rubroKey) {
  if (Array.isArray(galeria)) return galeria;
  return fotosDeRubro(rubroKey).galeria;
}

// Íconos para servicios (grilla_iconos): trazos simples de 24x24, sin librería. 6 por rubro, en orden.
export const ICONOS = {
  check: '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
  star: '<path d="m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z"/>',
  heart: '<path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  wrench: '<path d="M14.7 6.3a4 4 0 0 0-5 5L4 17l3 3 5.7-5.7a4 4 0 0 0 5-5l-2.4 2.4-2.6-.6-.6-2.6z"/>',
  scissors: '<circle cx="6" cy="6" r="2.5"/><circle cx="6" cy="18" r="2.5"/><path d="M8 7.5 20 18M8 16.5 20 6"/>',
  home: '<path d="M4 11 12 4l8 7v9h-5v-6H9v6H4z"/>',
  dumbbell: '<path d="M6 8v8M18 8v8M3 10v4M21 10v4M6 12h12"/>',
  paw: '<circle cx="7" cy="10" r="1.8"/><circle cx="11" cy="6.5" r="1.8"/><circle cx="15.5" cy="7" r="1.8"/><circle cx="18.5" cy="11" r="1.8"/><path d="M8 17c0-3 2-5 4-5s5 2 4 5c-.6 2-2 2.5-4 2.5S8 19 8 17z"/>',
  shirt: '<path d="M8 4 3 7l2.5 4L8 10v10h8V10l2.5 1L21 7l-5-3a4 4 0 0 1-8 0z"/>',
  utensils: '<path d="M7 3v8M5 3v5a2 2 0 0 0 4 0V3M7 11v10M17 3c-2 2-2.5 5-2.5 8H17v10"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="m11 12 9-9M16 7l3 3"/>',
  sparkle: '<path d="M12 3v5M12 16v5M3 12h5M16 12h5M6 6l3 3M15 15l3 3M18 6l-3 3M9 15l-3 3"/>',
  car: '<path d="M4 16v-4l2-5h12l2 5v4M4 16h16M7 19v-3M17 19v-3"/><circle cx="8" cy="13" r=".8"/><circle cx="16" cy="13" r=".8"/>',
  chat: '<path d="M4 5h16v11H9l-5 4z"/>',
  shield: '<path d="M12 3 5 6v6c0 4.5 3 7.5 7 9 4-1.5 7-4.5 7-9V6z"/>',
  calendar: '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M8 3v4M16 3v4"/>',
  bag: '<path d="M5 8h14l-1 12H6zM9 8a3 3 0 0 1 6 0"/>',
  cake: '<path d="M4 14h16v6H4zM6 14v-3h12v3M12 11V7"/>',
};

export const ICONOS_POR_RUBRO = {
  gastronomia: ["cake", "utensils", "heart", "clock", "bag", "star"],
  ropa: ["shirt", "bag", "sparkle", "star", "heart", "calendar"],
  cosmetica: ["sparkle", "heart", "star", "bag", "calendar", "check"],
  abogados: ["shield", "chat", "check", "calendar", "key", "clock"],
  arquitectura: ["home", "key", "check", "star", "calendar", "chat"],
  tiendas: ["bag", "star", "heart", "sparkle", "check", "clock"],
  ferreteria: ["wrench", "key", "shield", "bag", "clock", "check"],
  estetica: ["scissors", "sparkle", "heart", "star", "calendar", "clock"],
  veterinaria: ["paw", "heart", "shield", "calendar", "check", "clock"],
  inmobiliaria: ["home", "key", "shield", "calendar", "chat", "check"],
  gimnasio: ["dumbbell", "heart", "clock", "star", "calendar", "check"],
  taller: ["car", "wrench", "shield", "clock", "check", "key"],
  generico: ["star", "check", "heart", "shield", "chat", "clock"],
};

/**
 * Superficies (fondo, fondo alterno, tarjeta, texto, texto suave). view.mjs las vuelca como variables CSS
 * en <body>, así que son la única fuente de verdad. Un test exige AA (4.5:1) de texto y acento sobre cada una.
 * El tema `color` deriva las suyas del color secundario (ver view.mjs).
 */
export const SUPERFICIES_TEMA = {
  oscuro: { fondo: "#0c0c0d", alt: "#161618", tarjeta: "#1d1d20", texto: "#f5f5f4", suave: "#b9b9c0" },
  editorial: { fondo: "#f6f1e7", alt: "#ebe3d2", tarjeta: "#fbf8f1", texto: "#1c1917", suave: "#544e46" },
  calido: { fondo: "#fbf5ea", alt: "#f2e6d0", tarjeta: "#fffdf8", texto: "#2b2217", suave: "#5a4a38" },
  color: { fondo: "#fff4e8", alt: "#ffe6cc", tarjeta: "#ffffff", texto: "#1a1410", suave: "#4a3f35" },
  profesional: { fondo: "#ffffff", alt: "#f2f5f9", tarjeta: "#ffffff", texto: "#12202f", suave: "#46566a" },
  tipografico: { fondo: "#f3f3f0", alt: "#e6e6e1", tarjeta: "#fafaf8", texto: "#0d0d0d", suave: "#4b4b47" },
};

/** Superficies de los overrides `diseno.estilo`. */
export const SUPERFICIES = {
  claro: { fondo: "#ffffff", alt: "#f4f5f7", tarjeta: "#ffffff", texto: "#16181d", suave: "#4a5060" },
  calido: { fondo: "#fdf8f1", alt: "#f5ebdc", tarjeta: "#fffdf9", texto: "#2a2118", suave: "#5c4e3f" },
  oscuro: { fondo: "#0f1115", alt: "#171a21", tarjeta: "#1d212b", texto: "#f1f2f4", suave: "#b4b9c6" },
};
