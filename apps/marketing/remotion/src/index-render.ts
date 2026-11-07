// Entry point for the render service and the scripts: only the guion-driven
// compositions (Reel, Carrusel, Historia). Root.tsx stays the Studio entry.
import { registerRoot } from "remotion";
import { RootRender } from "./RootRender";

registerRoot(RootRender);
