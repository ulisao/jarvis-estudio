'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const L = require('../js/logica.js');

const FIXTURE = JSON.parse(fs.readFileSync(path.join(__dirname, 'payload_ejemplo.json'), 'utf8'));
const CLAVES = ['nombre', 'negocio', 'necesidad', 'detalle', 'contacto', 'horario', 'instagram', 'canal', 'pagina', 'creado'];

/* Tabla compartida con apps/consultas/tests/test_instagram.py: mismas reglas en JS y Python.
   null = inválido (la vista de Django lo guarda como ""). */
const CASOS_INSTAGRAM = [
  ['@foo.bar', 'foo.bar'],
  ['foo_bar', 'foo_bar'],
  ['https://www.instagram.com/foo.bar/?hl=es', 'foo.bar'],
  ['instagram.com/foo', 'foo'],
  ['', ''],
  ['no tiene', ''],
  ['foo bar', null],
  ['x'.repeat(31), null],
  ['x'.repeat(30), 'x'.repeat(30)],
  ['  @Foo  ', 'Foo'],
  ['HTTP://INSTAGRAM.COM/foo#x', 'foo'],
  ['No tengo', ''],
  ['https://example.com/foo', null],
];

test('clasificar: bot de WhatsApp', () => {
  assert.equal(L.clasificar('quiero un bot para WhatsApp'), 'bot');
  assert.equal(L.clasificar('necesito dar turnos'), 'bot');
  assert.equal(L.clasificar('un chatbot'), 'bot');
});

test('clasificar: web (ignora tildes y mayúsculas)', () => {
  assert.equal(L.clasificar('Una PÁGINA para mi negocio'), 'web');
  assert.equal(L.clasificar('quiero vender online'), 'web');
  assert.equal(L.clasificar('una tienda'), 'web');
});

test('clasificar: sistema', () => {
  assert.equal(L.clasificar('llevo el stock en un Excel'), 'sistema');
  assert.equal(L.clasificar('un sistema de gestión'), 'sistema');
});

test('clasificar: asistente', () => {
  assert.equal(L.clasificar('un asistente como Ulisao'), 'asistente');
  assert.equal(L.clasificar('quiero IA'), 'asistente');
});

test('clasificar: bot tiene prioridad sobre web, y lo desconocido es otra', () => {
  assert.equal(L.clasificar('web con bot de whatsapp'), 'bot');
  assert.equal(L.clasificar('no sé bien'), 'otra');
  assert.equal(L.clasificar(''), 'otra');
});

test('cuando: horarios', () => {
  assert.equal(L.cuando('A la mañana'), 'a la mañana');
  assert.equal(L.cuando('a la tarde'), 'a la tarde');
  assert.equal(L.cuando('de noche'), 'a la noche');
  assert.equal(L.cuando('Cuando sea'), 'apenas pueda');
  assert.equal(L.cuando('lunes 10hs'), 'en el horario que pediste');
  assert.equal(L.cuando(undefined), 'en el horario que pediste');
});

test('resumenTexto: incluye todos los campos y omite los vacíos', () => {
  const d = { nombre: 'Marta', negocio: 'Peluquería Marta', nec: 'bot', detalle: 'Dar turnos', contacto: '3472 555555', horario: 'A la tarde' };
  assert.equal(
    L.resumenTexto(d),
    ['Hola Ulises, te escribo desde tu web.', 'Nombre: Marta', 'Negocio: Peluquería Marta', 'Necesito: Bot de WhatsApp', 'Detalle: Dar turnos', 'Contacto: 3472 555555', 'Horario: A la tarde'].join('\n')
  );
  const sin = L.resumenTexto({ nombre: 'Ana', nec: 'web', contacto: 'a@b.com', horario: 'Cuando sea' });
  assert.ok(!sin.includes('Negocio:'));
  assert.ok(!sin.includes('Detalle:'));
  assert.ok(sin.includes('Necesito: Web o tienda online'));
});

test('armarPayload: exactamente las claves del contrato, canal web-chat', () => {
  const d = { nombre: 'Marta', negocio: 'Peluquería Marta', nec: 'bot', detalle: 'Dar turnos', contacto: '3472 555555', horario: 'A la tarde' };
  const p = L.armarPayload(d, 'https://ejemplo.com.ar/', '2026-10-21T15:30:00.000Z');
  assert.deepEqual(Object.keys(p).sort(), [...CLAVES].sort());
  assert.equal(p.canal, 'web-chat');
  assert.equal(p.necesidad, 'bot');
  assert.equal(p.pagina, 'https://ejemplo.com.ar/');
  assert.equal(p.creado, '2026-10-21T15:30:00.000Z');
});

test('normalizarInstagram: tabla compartida con Python', () => {
  for (const [entrada, esperado] of CASOS_INSTAGRAM) {
    assert.equal(L.normalizarInstagram(entrada), esperado, JSON.stringify(entrada));
  }
  assert.equal(L.normalizarInstagram(undefined), '');
});

test('armarPayload: instagram normalizado, vacío si no hay', () => {
  const base = { nombre: 'Ana', nec: 'otra', contacto: 'a@b.com', horario: 'x' };
  assert.equal(L.armarPayload({ ...base, instagram: 'foo.bar' }, 'https://x.y/').instagram, 'foo.bar');
  assert.equal(L.armarPayload(base, 'https://x.y/').instagram, '');
});

test('resumenTexto: línea Instagram solo si hay', () => {
  const d = { nombre: 'Ana', nec: 'web', contacto: 'a@b.com', horario: 'Cuando sea' };
  assert.ok(!L.resumenTexto(d).includes('Instagram'));
  assert.ok(L.resumenTexto({ ...d, instagram: 'foo.bar' }).split('\n').includes('Instagram: @foo.bar'));
});

test('armarPayload: negocio y detalle faltantes van como cadena vacía', () => {
  const p = L.armarPayload({ nombre: 'Ana', nec: 'otra', contacto: 'a@b.com', horario: 'Cuando sea' }, 'https://x.y/', '2026-01-01T00:00:00.000Z');
  assert.equal(p.negocio, '');
  assert.equal(p.detalle, '');
});

test('armarPayload: creado por defecto es ISO actual', () => {
  const p = L.armarPayload({ nombre: 'Ana', nec: 'otra', contacto: 'a@b.com', horario: 'x' }, 'https://x.y/');
  assert.ok(!Number.isNaN(Date.parse(p.creado)));
});

test('fixture payload_ejemplo.json tiene exactamente las claves de armarPayload', () => {
  assert.deepEqual(Object.keys(FIXTURE), CLAVES);
  assert.equal(FIXTURE.canal, 'web-chat');
  assert.ok(Object.keys(L.NEC).includes(FIXTURE.necesidad));
  const regenerado = L.armarPayload(
    { nombre: FIXTURE.nombre, negocio: FIXTURE.negocio, nec: FIXTURE.necesidad, detalle: FIXTURE.detalle, contacto: FIXTURE.contacto, horario: FIXTURE.horario, instagram: FIXTURE.instagram },
    FIXTURE.pagina, FIXTURE.creado
  );
  assert.deepEqual(regenerado, FIXTURE);
  assert.ok(L.contactoValido(FIXTURE.contacto));
  assert.equal(L.normalizarInstagram(FIXTURE.instagram), FIXTURE.instagram);
  assert.notEqual(FIXTURE.instagram, '');
});

test('contactoValido: emails y teléfonos', () => {
  assert.equal(L.contactoValido('marta@correo.com'), true);
  assert.equal(L.contactoValido('3472 43-0136'), true);
  assert.equal(L.contactoValido('+54 9 3472 430136'), true);
  assert.equal(L.contactoValido('123'), false);
  assert.equal(L.contactoValido('marta@correo'), false);
  assert.equal(L.contactoValido('hola'), false);
  assert.equal(L.contactoValido(''), false);
});

test('limpiarNombre: capitaliza, limita palabras y caracteres', () => {
  assert.equal(L.limpiarNombre('marta lópez'), 'Marta López');
  assert.equal(L.limpiarNombre('juan 123 pérez gómez de la fuente'), 'Juan Pérez Gómez');
  assert.equal(L.limpiarNombre('!!!'), '!!!');
  assert.equal(L.primero('Marta López'), 'Marta');
});

test('mensajeError: 429, otros HTTP y red', () => {
  assert.match(L.mensajeError({ status: 429 }, '3472 43-0136'), /muchas consultas/i);
  assert.match(L.mensajeError({ status: 500 }, '3472 43-0136'), /3472 43-0136/);
  assert.match(L.mensajeError(null, '3472 43-0136'), /WhatsApp/);
  assert.match(L.mensajeError({ status: 429 }, '3472 43-0136'), /3472 43-0136/);
});
