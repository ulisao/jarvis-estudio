import { BotonWhatsApp, T } from "./comunes.js";

function Texto({ v }) {
  return (
    <div className="hero-texto">
      <p className="rubro">
        <T v={v.rubro} />
      </p>
      <h1>
        <T v={v.nombre} />
      </h1>
      <p className="eslogan">
        <T v={v.eslogan} />
      </p>
      <p className="subtitulo">
        <T v={v.textos.hero_subtitulo} />
      </p>
      <div className="hero-acciones">
        <BotonWhatsApp v={v} />
        <a className="boton boton-ghost" href="#ubicacion">
          Cómo llegar
        </a>
      </div>
    </div>
  );
}

/** Imagen del hero: es el LCP, así que carga primero y con prioridad alta. */
function HeroImg({ img }) {
  return (
    <img
      className="hero-img"
      src={img.src}
      alt={img.alt || ""}
      width={img.width}
      height={img.height}
      loading="eager"
      fetchPriority="high"
      decoding="async"
    />
  );
}

/** Variantes: foto (a sangre con overlay), dividido (texto + foto), tipografico (sin foto). */
export default function Hero({ v }) {
  const variante = v.diseno.hero;
  if (variante === "foto") {
    return (
      <header id="inicio" className="hero hero--foto">
        <HeroImg img={v.heroImg} />
        <div className="wrap">
          <Texto v={v} />
        </div>
      </header>
    );
  }
  if (variante === "dividido") {
    return (
      <header id="inicio" className="hero hero--dividido">
        <Texto v={v} />
        <div className="hero-foto">
          <HeroImg img={v.heroImg} />
        </div>
      </header>
    );
  }
  return (
    <header id="inicio" className="hero hero--tipografico">
      <div className="wrap">
        <Texto v={v} />
      </div>
    </header>
  );
}
