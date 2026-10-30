import { useEffect, useState } from "react";
import { cancelRender, continueRender, delayRender } from "remotion";

/** Natural size of an image (holds the render until it is known). */
export function useDimensiones(src: string | undefined): { w: number; h: number } | null {
  const [dim, setDim] = useState<{ w: number; h: number } | null>(null);
  const [handle] = useState(() => (src ? delayRender(`Midiendo ${src}`) : null));
  useEffect(() => {
    if (!src || handle === null) return;
    const im = new window.Image();
    im.onload = () => {
      setDim({ w: im.naturalWidth, h: im.naturalHeight });
      continueRender(handle);
    };
    im.onerror = () => cancelRender(new Error(`No se pudo cargar ${src}`));
    im.src = src;
  }, [src, handle]);
  return dim;
}
