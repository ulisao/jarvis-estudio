import { MARGEN } from "./tokens";

export type Layout = {
  ancho: number;
  alto: number;
  margen: number;
  /** Top of the label row. */
  etiquetasY: number;
  /** Top of the signature row. */
  firmaY: number;
  /** Top of the editorial title in stills (carousel 290 under the rule, story 430). */
  topEditorial: number;
  /** Vertical band where the scene content is centered. */
  contenidoTop: number;
  contenidoBottom: number;
  /** Bottom edge of the burned-in captions (reel only). */
  subtitulosBottom: number;
  esHistoria: boolean;
  anchoMedia: number;
  altoMedia: number;
};

/** Story/reel 1080x1920 respects Instagram's UI: label row at 250, signature at 1610. */
export function layoutPara(ancho: number, alto: number): Layout {
  const esHistoria = alto >= 1700;
  if (esHistoria) {
    return {
      ancho,
      alto,
      margen: MARGEN,
      etiquetasY: 250,
      firmaY: 1610,
      topEditorial: 430,
      contenidoTop: 340,
      contenidoBottom: 1330,
      subtitulosBottom: 1530,
      esHistoria,
      anchoMedia: ancho - 2 * MARGEN,
      altoMedia: 700,
    };
  }
  // Carousel 1080x1350: re-proportioned, tighter top/bottom bands.
  return {
    ancho,
    alto,
    margen: MARGEN,
    etiquetasY: 84,
    firmaY: 1196,
    topEditorial: 290,
    contenidoTop: 176,
    contenidoBottom: 1120,
    subtitulosBottom: 0,
    esHistoria,
    anchoMedia: ancho - 2 * MARGEN,
    altoMedia: 560,
  };
}
