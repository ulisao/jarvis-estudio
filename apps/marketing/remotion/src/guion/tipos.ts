// Types mirroring guion.schema.json (the contract). Field names are Spanish on purpose.
export type Zoom = { x: number; y: number; escala: number };

type SoloReel = { duracion_s?: number; subtitulo?: string; narracion?: string };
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

export type Frase = { componente: "frase"; texto: string; chico?: string } & SoloReel;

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

export type Escena = Portada | Placa | Celular | Captura | Cierre | Numero | Frase | Tarjeta | Barras | Comparacion;

/** Voz del reel: archivo (copiado al bundle por el render) y el inicio en segundos de cada palabra. */
export type Audio = { archivo: string; palabras: { w: string; t: number }[]; sin_subtitulos?: number[] };

export type Guion = {
  version: 1;
  formato: "reel" | "carrusel" | "historia";
  es_demo: boolean;
  caption?: string;
  audio?: Audio;
  escenas: Escena[];
};
