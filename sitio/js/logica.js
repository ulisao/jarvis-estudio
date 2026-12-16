/* Lógica pura de Ulisao (sin DOM). Sirve en el navegador (window.UlisaoLogica)
   y en Node (require) para los tests con `node --test sitio/tests/`. */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.UlisaoLogica = api;
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const norm = s => String(s).normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

  /* Necesidades que Ulisao sabe clasificar. `ph` y `chips` son del paso "detalle". */
  const NEC = {
    web:       { label: 'Una web o tienda online', corto: 'Web o tienda online', plan: 'una web o tienda online', q: '¿Querés mostrar tu negocio o también vender online?', chips: ['Mostrar mi negocio', 'Vender online', 'Las dos cosas'] },
    bot:       { label: 'Un bot de WhatsApp', corto: 'Bot de WhatsApp', plan: 'un bot de WhatsApp', q: '¿Qué te gustaría que haga el bot?', chips: ['Responder consultas', 'Tomar pedidos', 'Dar turnos'] },
    sistema:   { label: 'Un sistema a medida', corto: 'Sistema a medida', plan: 'un proyecto a medida', q: 'Contame en una línea qué hacés hoy a mano o en un Excel.', ph: 'Ej.: anoto los pedidos en un cuaderno' },
    asistente: { label: 'Un asistente como vos', corto: 'Asistente con IA', plan: 'un asistente con IA', q: '¿Dónde querés que atienda tu asistente?', chips: ['En mi web', 'En WhatsApp', 'En los dos'] },
    otra:      { label: 'Otra cosa', corto: 'Otra cosa', q: 'Contame en una línea qué tenés en mente.', ph: 'Escribí tu idea' },
  };

  const cap = s => s.toLowerCase().replace(/(^|\s)(\p{L})/gu, (m, a, b) => a + b.toUpperCase());
  const primero = s => s.split(' ')[0];

  function clasificar(t) {
    t = norm(t);
    if (/(whats|wpp|wsp|bot|chatbot|turno|reserva)/.test(t)) return 'bot';
    if (/(web|pagina|tienda|ecommerce|e-commerce|catalogo|google|landing|vender)/.test(t)) return 'web';
    if (/(sistema|software|stock|excel|gestion|planilla|odoo|erp|factur|inventario|app)/.test(t)) return 'sistema';
    if (/(asistente|ulisao|\bia\b|inteligencia|voz|recepcion)/.test(t)) return 'asistente';
    return 'otra';
  }

  function cuando(h) {
    const n = norm(h || '');
    if (n.includes('manana')) return 'a la mañana';
    if (n.includes('tarde')) return 'a la tarde';
    if (n.includes('noche')) return 'a la noche';
    if (n.includes('cuando')) return 'apenas pueda';
    return 'en el horario que pediste';
  }

  /* Instagram opcional. Devuelve el usuario sin @ ('' si no tiene) o null si el texto no es
     un usuario válido. Mismas reglas que normalizar_instagram en apps/consultas/instagram.py. */
  const IG_NINGUNO = /^(no|no tiene|no tengo|ninguno|ninguna|nada)$/;
  const IG_USUARIO = /^[A-Za-z0-9._]{1,30}$/;
  const IG_URL = /^(?:https?:\/\/)?(?:www\.)?instagram\.com\/([^/?#]*)/i;
  function normalizarInstagram(text) {
    let t = String(text == null ? '' : text).trim();
    if (!t || IG_NINGUNO.test(norm(t))) return '';
    const url = IG_URL.exec(t);
    if (url) t = url[1];
    else if (t.startsWith('@')) t = t.slice(1);
    return IG_USUARIO.test(t) ? t : null;
  }

  function resumenTexto(d) {
    return ['Hola Ulises, te escribo desde tu web.', `Nombre: ${d.nombre}`, d.negocio && `Negocio: ${d.negocio}`, `Necesito: ${NEC[d.nec].corto}`, d.detalle && `Detalle: ${d.detalle}`, d.instagram && `Instagram: @${d.instagram}`, `Contacto: ${d.contacto}`, `Horario: ${d.horario}`].filter(Boolean).join('\n');
  }

  /* Cuerpo exacto del POST a /api/ulisao/consultas/. `pagina` y `creado` se inyectan
     para que la función sea pura (el navegador pasa location.href y la hora actual). */
  function armarPayload(d, pagina, creado) {
    return {
      nombre: d.nombre,
      negocio: d.negocio || '',
      necesidad: d.nec,
      detalle: d.detalle || '',
      contacto: d.contacto,
      horario: d.horario,
      instagram: d.instagram || '',
      canal: 'web-chat',
      pagina,
      creado: creado || new Date().toISOString(),
    };
  }

  function contactoValido(text) {
    const t = String(text || '').trim();
    const mail = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(t);
    return mail || t.replace(/\D/g, '').length >= 8;
  }

  function limpiarNombre(text) {
    const limpio = cap(text.replace(/[^\p{L}\s'.-]/gu, ' ').trim().split(/\s+/).slice(0, 3).join(' ')).slice(0, 40);
    return limpio || text.slice(0, 40);
  }

  /* Mensaje para el chat cuando el envío falla. `err` trae `status` si hubo respuesta HTTP. */
  function mensajeError(err, waVisible) {
    if (err && err.status === 429) {
      return `Llegaron muchas consultas juntas y no pude enviarla ahora. Probá de nuevo en unos minutos, o escribile a Ulises por WhatsApp al ${waVisible} y pasale este resumen.`;
    }
    return `No pude enviarla. Escribile a Ulises por WhatsApp al ${waVisible} y pasale este resumen.`;
  }

  return { norm, NEC, cap, primero, clasificar, cuando, resumenTexto, armarPayload, contactoValido, limpiarNombre, mensajeError, normalizarInstagram };
});
