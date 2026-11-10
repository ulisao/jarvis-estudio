// Script and timeline of the "Ulisao at 3 AM" demo reel. Ulisao's lines are the
// real copy from sitio/js/ulisao.js; the customer and their data are made up.
export const FPS = 30;

export type PasoChat =
  | { tipo: "ulisao"; texto: string; lectura: number; instantaneo?: boolean }
  | { tipo: "cliente"; texto: string; tipeo: number; pausa: number }
  | { tipo: "resumen"; lectura: number };

export const RESUMEN = {
  id: "J-K3F9A",
  filas: [
    ["Nombre", "Marta"],
    ["Negocio", "Rotisería La Esquina"],
    ["Necesita", "Bot de WhatsApp"],
    ["Detalle", "Tomar pedidos"],
    ["Contacto", "11 5555-0100"],
    ["Horario", "A la mañana"],
  ],
} as const;

export const CHAT: PasoChat[] = [
  {
    tipo: "ulisao",
    instantaneo: true,
    lectura: 70,
    texto:
      "Hola, soy Ulisao, el asistente automático del estudio. Te hago unas preguntas cortas y le paso tu consulta a Ulises, que es quien te va a responder. ¿Cómo te llamás?",
  },
  { tipo: "cliente", texto: "Marta", tipeo: 10, pausa: 4 },
  { tipo: "ulisao", texto: "Un gusto, Marta. ¿Qué necesitás?", lectura: 18 },
  { tipo: "cliente", texto: "Quiero que mi rotisería tome pedidos por WhatsApp", tipeo: 30, pausa: 4 },
  { tipo: "ulisao", texto: "¿Qué te gustaría que haga el bot?", lectura: 20 },
  { tipo: "cliente", texto: "Tomar pedidos", tipeo: 10, pausa: 4 },
  { tipo: "ulisao", texto: "¿Cómo se llama tu negocio y de qué rubro es?", lectura: 22 },
  { tipo: "cliente", texto: "Rotisería La Esquina", tipeo: 12, pausa: 4 },
  { tipo: "ulisao", texto: "Perfecto. ¿A qué WhatsApp o email te escribe Ulises?", lectura: 22 },
  { tipo: "cliente", texto: "11 5555-0100", tipeo: 10, pausa: 4 },
  { tipo: "ulisao", texto: "¿En qué horario te queda mejor que te escriba?", lectura: 20 },
  { tipo: "cliente", texto: "A la mañana", tipeo: 10, pausa: 4 },
  { tipo: "ulisao", texto: "Listo, Marta. Esto es lo que le paso a Ulises:", lectura: 12 },
  { tipo: "resumen", lectura: 90 },
  { tipo: "ulisao", texto: "Ya le llegó. Ulises te escribe a la mañana. ¡Gracias, Marta!", lectura: 45 },
];

export const TYPING = 10;
export const FRAMES_GANCHO = 105;
export const FRAMES_PAGO = 105;
export const FRAMES_CIERRE = 105;

/** Timed chat step. `desde`: typing starts; `visible`: the bubble shows up. */
export type PasoLinea = { paso: PasoChat; desde: number; visible: number };

export function lineaChat(pasos: PasoChat[] = CHAT): { pasos: PasoLinea[]; total: number } {
  let t = 6;
  const linea = pasos.map((paso): PasoLinea => {
    const desde = t;
    if (paso.tipo === "cliente") {
      const visible = desde + paso.tipeo + paso.pausa;
      t = visible;
      return { paso, desde, visible };
    }
    const visible = paso.tipo === "ulisao" && !paso.instantaneo ? desde + TYPING : desde;
    t = visible + paso.lectura;
    return { paso, desde, visible };
  });
  return { pasos: linea, total: t };
}

export function framesDelReel(): number {
  return FRAMES_GANCHO + lineaChat().total + FRAMES_PAGO + FRAMES_CIERRE;
}
