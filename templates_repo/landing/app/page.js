import { loadContent } from "../lib/content.mjs";
import { buildView, isCompletar } from "../lib/view.mjs";

// Muestra el texto; si quedó "[COMPLETAR]" lo resalta para que Ulises lo vea en el preview.
function T({ v }) {
  return isCompletar(v) ? <mark className="completar">{v}</mark> : v;
}

function WhatsAppIcon() {
  return (
    <svg viewBox="0 0 24 24" width="28" height="28" aria-hidden="true" focusable="false">
      <path
        fill="currentColor"
        d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5-1.3A10 10 0 1 0 12 2Zm0 18.2c-1.5 0-3-.4-4.3-1.2l-.3-.2-3 .8.8-2.9-.2-.3A8.2 8.2 0 1 1 12 20.2Zm4.5-6.1c-.2-.1-1.5-.7-1.7-.8-.2-.1-.4-.1-.6.1l-.8 1c-.1.2-.3.2-.5.1a6.7 6.7 0 0 1-3.3-2.9c-.3-.4.3-.4.7-1.3.1-.2 0-.3 0-.4l-.8-1.8c-.2-.5-.4-.4-.6-.4h-.5c-.2 0-.4.1-.7.3-.2.3-.9.9-.9 2.2s.9 2.5 1 2.7c.1.2 1.8 2.8 4.4 3.9 1.6.7 2.3.8 3.1.6.5-.1 1.5-.6 1.7-1.2.2-.6.2-1.1.2-1.2-.1-.1-.3-.2-.5-.3Z"
      />
    </svg>
  );
}

export default function Page() {
  const v = buildView(loadContent().data);
  const t = v.textos;
  const anio = new Date().getFullYear();

  return (
    <>
      <header className="hero">
        <div className="wrap">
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
            <T v={t.hero_subtitulo} />
          </p>
          {v.wa ? (
            <a className="boton" href={v.wa} target="_blank" rel="noopener noreferrer">
              <T v={t.cta} />
            </a>
          ) : (
            <p className="boton boton-inactivo">
              <T v={t.cta} /> (WhatsApp <T v={v.whatsapp} />)
            </p>
          )}
        </div>
      </header>

      <main>
        <section id="servicios" className="seccion">
          <div className="wrap">
            <h2>
              <T v={t.servicios_titulo} />
            </h2>
            <ul className="servicios">
              {v.servicios.map((s, i) => (
                <li key={i} className="tarjeta">
                  <h3>
                    <T v={s.titulo} />
                  </h3>
                  <p>
                    <T v={s.descripcion} />
                  </p>
                  {s.precio ? (
                    <p className="precio">
                      <T v={s.precio} />
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section id="nosotros" className="seccion seccion-alt">
          <div className="wrap">
            <h2>
              <T v={t.sobre_nosotros_titulo} />
            </h2>
            {t.parrafos.map((p, i) => (
              <p key={i}>
                <T v={p} />
              </p>
            ))}
          </div>
        </section>

        {v.resenas.length > 0 ? (
          <section id="resenas" className="seccion">
            <div className="wrap">
              <h2>
                <T v={t.resenas_titulo} />
              </h2>
              <ul className="resenas">
                {v.resenas.map((r, i) => (
                  <li key={i}>
                    <figure className="tarjeta">
                      <blockquote>{r.texto}</blockquote>
                      <figcaption>{r.autor}</figcaption>
                    </figure>
                  </li>
                ))}
              </ul>
            </div>
          </section>
        ) : null}

        <section id="ubicacion" className="seccion seccion-alt">
          <div className="wrap">
            <h2>
              <T v={t.ubicacion_titulo} />
            </h2>
            <div className="ubicacion">
              <div>
                <p className="direccion">
                  <T v={v.direccion} />, <T v={v.localidad} />
                </p>
                {v.mapaLink ? (
                  <p>
                    <a href={v.mapaLink} target="_blank" rel="noopener noreferrer">
                      Abrir en Google Maps
                    </a>
                  </p>
                ) : null}
                <h3>Horarios</h3>
                <dl className="horarios">
                  {v.horarios.map((h, i) => (
                    <div key={i}>
                      <dt>
                        <T v={h.dias} />
                      </dt>
                      <dd>
                        <T v={h.horas} />
                      </dd>
                    </div>
                  ))}
                </dl>
              </div>
              {v.mapa ? (
                <iframe
                  className="mapa"
                  src={v.mapa}
                  title={`Mapa: ${v.direccion}, ${v.localidad}`}
                  loading="lazy"
                  referrerPolicy="no-referrer-when-downgrade"
                  allowFullScreen
                />
              ) : null}
            </div>
          </div>
        </section>
      </main>

      <footer className="pie">
        <div className="wrap">
          <p>
            © {anio} <T v={v.nombre} />
          </p>
        </div>
      </footer>

      {v.wa ? (
        <a
          className="wa-flotante"
          href={v.wa}
          target="_blank"
          rel="noopener noreferrer"
          aria-label={`Escribinos por WhatsApp a ${v.nombre}`}
        >
          <WhatsAppIcon />
        </a>
      ) : (
        <span className="wa-flotante wa-inactivo" title="WhatsApp [COMPLETAR]">
          <WhatsAppIcon />
          <mark className="completar">[COMPLETAR]</mark>
        </span>
      )}
    </>
  );
}
