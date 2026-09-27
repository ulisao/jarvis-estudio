// Nodo Code "Armar respuesta" (modo: Run Once for All Items).
// `npm run render` antepone `const CONTENIDO = {...};` con los datos de content.json.
// Para cambiar textos, conviene editar content.json y volver a generar el flujo.
//
// Entrada: el POST de la WhatsApp Cloud API (webhook de Meta).
// Salida: un item por mensaje de texto recibido:
//   { to, phone_number_id, respuesta, intencion, derivar, aviso }
// Estados de entrega, mensajes propios, repetidos o de clientes en pausa: no salen (sin respuesta).

const C = CONTENIDO;
const COMPLETAR = '[COMPLETAR]';
const PAUSA_HORAS = C.derivar_a && Number.isInteger(C.derivar_a.pausa_horas) ? C.derivar_a.pausa_horas : 12;
const MSJ = Object.assign(
  {
    bienvenida: '¡Hola! Gracias por escribir a ' + C.nombre + '.',
    no_entendi: 'Perdón, no entendí la consulta.',
    derivacion: 'Listo, le avisamos a una persona del equipo y te escribe en cuanto pueda.',
  },
  C.mensajes || {},
);

// Sin tildes, en minúsculas y con un solo espacio: "¿Dónde ESTÁN?" -> "donde estan"
function normalizar(s) {
  return String(s || '')
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9ñ]+/g, ' ')
    .trim();
}

// La palabra clave tiene que aparecer al principio de una palabra: "hora" pega con "horarios"
// pero no con "ahora". Frases de varias palabras también ("mercado pago").
function aparece(texto, clave) {
  const k = normalizar(clave);
  if (!k) return false;
  return (' ' + texto).includes(' ' + k);
}

function puntaje(texto, claves) {
  return claves.reduce((n, k) => n + (aparece(texto, k) ? 1 : 0), 0);
}

const VACIAS = new Set([
  'tienen', 'tiene', 'hacen', 'hace', 'puedo', 'pueden', 'quiero', 'donde', 'cuando', 'cuanto', 'para', 'como',
  'esta', 'estan', 'este', 'ustedes', 'algun', 'alguna', 'algo', 'sobre', 'desde', 'hasta', 'cual', 'cuales',
  'hola', 'tipo', 'cosa', 'cosas', 'completar',
]);
function clavesDeFaq(f) {
  if (f.palabras_clave && f.palabras_clave.length) return f.palabras_clave;
  return normalizar(f.pregunta)
    .split(' ')
    .filter((w) => w.length >= 4 && !VACIAS.has(w));
}

const INTENCIONES = {
  humano: ['humano', 'persona', 'hablar con', 'atencion', 'asesor', 'operador', 'encargad', 'dueno', 'alguien'],
  horarios: ['horario', 'hora', 'abren', 'abierto', 'abre', 'cierran', 'cierra', 'atienden', 'cuando'],
  direccion: ['direccion', 'donde', 'ubicacion', 'ubicad', 'llegar', 'calle', 'mapa', 'local'],
  precios: ['precio', 'cuanto', 'cuesta', 'sale', 'salen', 'valor', 'costo', 'lista', 'tarifa'],
  saludo: ['hola', 'buen dia', 'buenos dias', 'buenas', 'menu', 'inicio', 'opciones'],
};
// Desempate: pesa más lo que va primero
const PRIORIDAD = ['humano', 'faq', 'horarios', 'direccion', 'precios', 'saludo'];
const MENU_NUMEROS = { '1': 'horarios', '2': 'direccion', '3': 'precios', '4': 'humano' };

function menu() {
  const lineas = ['1. Horarios', '2. Dirección', '3. Precios', '4. Hablar con una persona'];
  let t = 'Escribí el número o tu consulta:\n' + lineas.join('\n');
  const faqs = (C.faqs || []).filter((f) => f.respuesta !== COMPLETAR);
  if (faqs.length) {
    t += '\n\nTambién podés preguntar, por ejemplo:\n' + faqs.slice(0, 5).map((f) => '• ' + f.pregunta).join('\n');
  }
  return t;
}

function textoHorarios() {
  return 'Nuestros horarios:\n' + C.horarios.map((h) => '• ' + h.dias + ': ' + h.horas).join('\n');
}

function textoDireccion() {
  return 'Estamos en ' + C.direccion + ', ' + C.localidad + '.';
}

function textoPrecios() {
  const conPrecio = C.servicios.filter((s) => s.precio && s.precio !== COMPLETAR);
  if (!conPrecio.length) {
    return 'Los precios los pasamos por consulta. Escribí 4 y te contacta una persona.';
  }
  const lineas = C.servicios.map((s) => '• ' + s.titulo + ': ' + (s.precio && s.precio !== COMPLETAR ? s.precio : 'consultar'));
  return 'Precios:\n' + lineas.join('\n') + '\n\nPara otra consulta escribí 4 y te contacta una persona.';
}

// Devuelve { intencion, respuesta, derivar }
function responder(textoOriginal) {
  const t = normalizar(textoOriginal);
  let intencion = MENU_NUMEROS[t] || null;
  let faqElegida = null;

  if (!intencion) {
    const puntos = {};
    for (const [nombre, claves] of Object.entries(INTENCIONES)) puntos[nombre] = puntaje(t, claves);
    let mejorFaq = 0;
    for (const f of C.faqs || []) {
      const p = puntaje(t, clavesDeFaq(f));
      if (p > mejorFaq) {
        mejorFaq = p;
        faqElegida = f;
      }
    }
    // Las palabras clave de una FAQ son específicas: pesan doble ("cuánto sale el envío" -> FAQ de envíos).
    puntos.faq = mejorFaq * 2;
    let mejor = 0;
    for (const nombre of PRIORIDAD) {
      if (puntos[nombre] > mejor) {
        mejor = puntos[nombre];
        intencion = nombre;
      }
    }
  }

  switch (intencion) {
    case 'humano':
      return { intencion, respuesta: MSJ.derivacion, derivar: true };
    case 'horarios':
      return { intencion, respuesta: textoHorarios(), derivar: false };
    case 'direccion':
      return { intencion, respuesta: textoDireccion(), derivar: false };
    case 'precios':
      return { intencion, respuesta: textoPrecios(), derivar: false };
    case 'faq':
      if (faqElegida.respuesta === COMPLETAR) {
        // Respuesta todavía sin cargar: mejor que conteste una persona.
        return { intencion: 'humano', respuesta: MSJ.derivacion, derivar: true };
      }
      return { intencion, respuesta: faqElegida.respuesta, derivar: false };
    case 'saludo':
      return { intencion, respuesta: MSJ.bienvenida + '\n\n' + menu(), derivar: false };
    default:
      return { intencion: 'no_entendi', respuesta: MSJ.no_entendi + '\n\n' + menu(), derivar: false };
  }
}

// Memoria del flujo (n8n la guarda solo en ejecuciones de producción, con el flujo activo).
const memoria = typeof $getWorkflowStaticData === 'function' ? $getWorkflowStaticData('global') : {};
memoria.pausados = memoria.pausados || {};
memoria.vistos = memoria.vistos || [];
const ahora = Date.now();

const salida = [];
for (const item of $input.all()) {
  const body = (item.json && item.json.body) || {};
  if (body.object !== 'whatsapp_business_account') continue;
  for (const entry of body.entry || []) {
    for (const change of entry.changes || []) {
      const value = change.value || {};
      const phoneNumberId = value.metadata && value.metadata.phone_number_id;
      for (const m of value.messages || []) {
        if (!phoneNumberId || !m.from) continue;
        // Meta reintenta si tardamos: no contestar dos veces el mismo mensaje.
        if (m.id && memoria.vistos.includes(m.id)) continue;
        if (m.id) memoria.vistos = memoria.vistos.concat(m.id).slice(-200);
        // Cliente derivado hace poco: lo atiende una persona, el bot no se mete.
        const hasta = memoria.pausados[m.from];
        if (hasta && hasta > ahora) continue;

        let texto = '';
        if (m.type === 'text' && m.text) texto = m.text.body;
        else if (m.type === 'button' && m.button) texto = m.button.text;
        else if (m.type === 'interactive' && m.interactive) {
          const r = m.interactive.button_reply || m.interactive.list_reply || {};
          texto = r.title || '';
        }

        const r = texto ? responder(texto) : { intencion: 'no_texto', respuesta: MSJ.bienvenida + '\n\n' + menu(), derivar: false };
        if (r.derivar && PAUSA_HORAS > 0) memoria.pausados[m.from] = ahora + PAUSA_HORAS * 3600 * 1000;

        const contacto = (value.contacts || []).find((c) => c.wa_id === m.from);
        const nombreCliente = contacto && contacto.profile && contacto.profile.name ? contacto.profile.name : '(sin nombre)';
        salida.push({
          json: {
            to: m.from,
            phone_number_id: phoneNumberId,
            respuesta: r.respuesta.slice(0, 4096),
            intencion: r.intencion,
            derivar: r.derivar,
            aviso: r.derivar
              ? 'Un cliente pidió hablar con una persona por WhatsApp.\n\n' +
                'Nombre: ' + nombreCliente + '\n' +
                'Número: +' + m.from + '\n' +
                'Mensaje: ' + (texto || '(no es texto)') + '\n\n' +
                'El bot no le va a contestar a este número durante ' + PAUSA_HORAS + ' horas.'
              : '',
          },
        });
      }
    }
  }
}

// Limpieza de pausas vencidas
for (const [num, hasta] of Object.entries(memoria.pausados)) {
  if (hasta <= ahora) delete memoria.pausados[num];
}

return salida;
