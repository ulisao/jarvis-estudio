import { BotonInstagram, BotonPrincipal } from "./comunes.js";

function Texto({ v }) {
  return (
    <div className="hero-texto">
      {v.rubro ? <p className="rubro">{v.rubro}</p> : null}
      {v.nombre ? <h1>{v.nombre}</h1> : null}
      {v.eslogan ? <p className="eslogan">{v.eslogan}</p> : null}
      {v.textos.hero_subtitulo ? <p className="subtitulo">{v.textos.hero_subtitulo}</p> : null}
      <div className="hero-acciones">
        <BotonPrincipal v={v} />
        {v.secciones.ubicacion ? (
          <a className="boton boton-ghost" href="#ubicacion">
            Cómo llegar
          </a>
        ) : v.wa ? (
          <BotonInstagram v={v} className="boton-ghost" texto="Instagram" />
        ) : null}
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

/** Cinta de texto en movimiento (tema color): nombre, rubro y localidad repetidos. Decorativa. */
function Cinta({ v }) {
  const palabras = [v.nombre, v.rubro, v.localidad].filter(Boolean);
  if (!palabras.length) return null;
  const tira = Array.from({ length: 6 }, () => palabras).flat();
  return (
    <div className="cinta" aria-hidden="true">
      <div className="cinta-pista">
        {[0, 1].map((n) => (
          <span key={n}>
            {tira.map((p, i) => (
              <b key={i}>{p}</b>
            ))}
          </span>
        ))}
      </div>
    </div>
  );
}

/**
 * Variantes: foto (a sangre con overlay), dividido (texto + foto), tipografico (título enorme).
 * En los temas color y tipografico el hero tipográfico también lleva la foto.
 */
export default function Hero({ v }) {
  const variante = v.diseno.hero;
  const tema = v.diseno.tema;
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
  const conFoto = tema === "color" || tema === "tipografico";
  return (
    <>
      <header id="inicio" className={`hero hero--tipografico${conFoto ? " hero--con-foto" : ""}`}>
        <div className="wrap">
          <Texto v={v} />
          {conFoto ? (
            <div className="hero-foto">
              <HeroImg img={v.heroImg} />
            </div>
          ) : null}
        </div>
      </header>
      {tema === "color" ? <Cinta v={v} /> : null}
    </>
  );
}
