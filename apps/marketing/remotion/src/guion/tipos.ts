// Types mirroring guion.schema.json (the contract). Field names are Spanish on purpose.
export type Zoom = { x: number; y: number; escala: number };

/** Cómo sale la escena (solo reel): fundido por defecto. */
export type Transicion = "fundido" | "deslizar" | "zoom" | "barrido";

type SoloReel = { duracion_s?: number; subtitulo?: string; narracion?: string; transicion?: Transicion };
// Solo historia: sugerencia del sticker de Instagram a poner a mano (≤ 120).
type SoloHistoria = { sticker?: string };

export type Portada = {
  componente: "portada";
  etiqueta: string;
  titulo: string;
  contador?: string;
  texto?: string;
} & SoloReel &
  SoloHistoria;

export type Placa = {
  componente: "placa";
  titulo: string;
  texto?: string;
  items?: string[];
} & SoloReel &
  SoloHistoria;

export type Celular = {
  componente: "celular";
  imagen: string;
  texto: string;
} & SoloReel &
  SoloHistoria;

export type Captura = {
  componente: "captura";
  imagen?: string;
  video?: string;
  zoom?: Zoom;
  texto: string;
} & SoloReel &
  SoloHistoria;

export type Cierre = {
  componente: "cierre";
  cta?: string;
} & SoloReel &
  SoloHistoria;

export type Tono = "neutro" | "pierde" | "gana";

// Escenas animadas (estilo motion explainer): solo en reels.
export type Numero = {
  componente: "numero";
  antes?: string;
  valor: number;
  desde?: number;
  prefijo?: string;
  sufijo?: string;
  despues?: string;
  tono?: Tono;
} & SoloReel;

export type EfectoFrase = "palabras" | "mascara" | "escala";
export type Frase = { componente: "frase"; texto: string; chico?: string; efecto?: EfectoFrase } & SoloReel;

export type Tarjeta = {
  componente: "tarjeta";
  arriba?: string;
  encabezado?: string;
  titulo: string;
  filas?: { etiqueta: string; valor: string }[];
  destacado?: string;
  tono?: Tono;
} & SoloReel;

export type Barras = {
  componente: "barras";
  titulo: string;
  barras: { etiqueta: string; valor: number }[];
  total?: string;
} & SoloReel;

export type Lado = { titulo: string; items: string[] };
export type Comparacion = { componente: "comparacion"; titulo: string; izquierda: Lado; derecha: Lado } & SoloReel;

export type Mensaje = { de: "cliente" | "negocio"; texto: string; hora?: string };
export type Chat = { componente: "chat"; arriba?: string; encabezado?: string; mensajes: Mensaje[] } & SoloReel;

export type Paso = { titulo: string; detalle?: string };
export type Pasos = { componente: "pasos"; titulo: string; pasos: Paso[]; automatico?: boolean } & SoloReel;

export type Navegador = {
  componente: "navegador";
  url: string;
  arriba?: string;
  imagen?: string;
  titulo?: string;
  filas?: { etiqueta: string; valor: string }[];
  boton?: string;
} & SoloReel;

export type Lista = { componente: "lista"; titulo: string; items: string[]; accion?: "tachar" | "tildar" } & SoloReel;

/** Escena con el personaje de Ulises hablando a cámara y un cartel arriba (gancho o cierre). */
export type Presentador = {
  componente: "presentador";
  texto: string;
  chico?: string;
  pose?: "neutral" | "senala" | "sorprendido" | "pulgar" | "pensativo" | "risa";
} & SoloReel;

export type Escena =
  | Portada
  | Placa
  | Celular
  | Captura
  | Cierre
  | Numero
  | Frase
  | Tarjeta
  | Barras
  | Comparacion
  | Chat
  | Pasos
  | Navegador
  | Lista
  | Presentador;

/** Voz del reel: archivo (copiado al bundle por el render) y el inicio en segundos de cada palabra. */
export type Audio = { archivo: string; palabras: { w: string; t: number }[]; sin_subtitulos?: number[] };

export type Guion = {
  version: 1;
  formato: "reel" | "carrusel" | "historia";
  es_demo: boolean;
  caption?: string;
  /** Dirección creativa del reel (no se renderiza). */
  concepto?: string;
  audio?: Audio;
  escenas: Escena[];
};
