// Types mirroring guion.schema.json (the contract). Field names are Spanish on purpose.
export type Zoom = { x: number; y: number; escala: number };

type SoloReel = { duracion_s?: number; subtitulo?: string };

export type Portada = {
  componente: "portada";
  etiqueta: string;
  titulo: string;
  contador?: string;
  texto?: string;
} & SoloReel;

export type Placa = {
  componente: "placa";
  titulo: string;
  texto?: string;
  items?: string[];
} & SoloReel;

export type Celular = {
  componente: "celular";
  imagen: string;
  texto: string;
} & SoloReel;

export type Captura = {
  componente: "captura";
  imagen?: string;
  video?: string;
  zoom?: Zoom;
  texto: string;
} & SoloReel;

export type Cierre = {
  componente: "cierre";
  cta?: string;
} & SoloReel;

export type Escena = Portada | Placa | Celular | Captura | Cierre;

export type Guion = {
  version: 1;
  formato: "reel" | "carrusel";
  es_demo: boolean;
  escenas: Escena[];
};
