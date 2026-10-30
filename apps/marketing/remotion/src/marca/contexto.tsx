import React, { createContext, useContext } from "react";
import type { Layout } from "./layout";

export type ContextoEscena = {
  layout: Layout;
  esReel: boolean;
  esDemo: boolean;
  /** 0-based index of the scene inside the guion. */
  indice: number;
  total: number;
  /** Length of the scene in frames; undefined in stills (everything settled). */
  duracionFrames?: number;
  /** Label of the first portada, reused in the top row of carousel slides. */
  etiquetaGlobal: string;
};

const Ctx = createContext<ContextoEscena | null>(null);

export const ProveedorEscena: React.FC<{
  valor: ContextoEscena;
  children: React.ReactNode;
}> = ({ valor, children }) => <Ctx.Provider value={valor}>{children}</Ctx.Provider>;

export function useEscena(): ContextoEscena {
  const v = useContext(Ctx);
  if (!v) throw new Error("useEscena fuera de ProveedorEscena");
  return v;
}
