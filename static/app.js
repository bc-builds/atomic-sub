const $ = id => document.getElementById(id);
const crear = (etiqueta, clase = '', texto = '') => { const e = document.createElement(etiqueta); e.className = clase; e.textContent = texto; return e; };
const boton = (texto, alPulsar) => { const b = crear('button', 'accion', texto); b.type = 'button'; b.onclick = alPulsar; return b; };
const NOMBRES = { rapida: 'Rápida', buena: 'Buena', maxima: 'La mejor' };
let sistema, tanda = [], sinPeli = [];

async function api(ruta, metodo = 'GET', cuerpo) {
  let res;
  const crudo = cuerpo instanceof Blob;
  try {
    res = await fetch(ruta, { method: metodo, headers: { 'X-Atomic': 'sub', ...(cuerpo && { 'Content-Type': crudo ? 'application/octet-stream' : 'application/json' }) },
      body: cuerpo && (crudo ? cuerpo : JSON.stringify(cuerpo)) });
  } catch { throw Error('La app no responde. ¿Sigue abierta?'); }
  const datos = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) throw Error(datos?.error || 'Algo ha fallado.');
  return datos;
}
function avisar(...textos) {
  $('aviso').hidden = !textos.length;
  $('aviso').replaceChildren(...textos.map(t => { const p = crear('p'); p.append(crear('span', '', t)); return p; }));
}
const fallar = p => p.catch(e => avisar(e.message));
const peso = b => b >= 1e9 ? (b / 1e9).toFixed(1).replace('.', ',') + ' GB' : Math.max(1, Math.round(b / 1e6)) + ' MB';
const dura = s => s >= 3600 ? `${Math.floor(s / 3600)} h ${Math.round(s % 3600 / 60)} min` : s >= 60 ? `${Math.round(s / 60)} min` : `${Math.round(s)} s`;
const nombreDe = id => sistema.habla.find(h => h.id === id)?.nombre;
const recordar = (k, v) => localStorage.setItem(k, JSON.stringify(v));
const recuerdo = (k, si_no) => { try { return JSON.parse(localStorage.getItem(k)) ?? si_no; } catch { return si_no; } };

// ---- lo que has soltado ----
function opcion(tipo, nombre, valor, texto, puesta) {
  const l = crear('label'), i = crear('input');
  Object.assign(i, { type: tipo, name: nombre, value: valor, defaultChecked: puesta });
  l.append(i, crear('span', '', texto));
  return l;
}
function grupo(titulo, ...dentro) {
  const f = crear('fieldset'), o = crear('div', 'opciones');
  o.append(...dentro);
  f.append(crear('legend', '', titulo), o);
  return f;
}
const casillaDe = (nombre, texto, puesta) => {
  const l = crear('label', 'marca'), m = crear('input');
  Object.assign(m, { type: 'checkbox', name: nombre, defaultChecked: puesta });
  l.append(m, crear('span', '', texto));
  return l;
};
function describir(p) {
  const canales = { 1: 'mono', 2: 'estéreo', 6: '5.1', 8: '7.1' }[p.canales];
  return [p.idioma ? nombreDe(p.idioma) : `Pista ${p.n + 1}`, p.titulo, canales].filter(Boolean).join(' / ');
}

function describirSub(s) {
  return [s.idioma ? nombreDe(s.idioma) : `pista ${s.n + 1}`, s.titulo && s.titulo !== nombreDe(s.idioma) && s.titulo, s.sordos && 'para sordos'].filter(Boolean).join(' / ');
}

const capitulo = n => n.match(/s?(\d{1,2})[xe](\d{1,3})/i)?.slice(1).map(Number).join('x');
const sinCola = n => n.toLowerCase().replace(/\.[^.]*$/, '');
function deQuien(s) {   // con varias a la vez: por el nombre o por el capítulo
  const van = tanda.filter(a => sinCola(s.nombre).startsWith(sinCola(a.nombre)));
  const cap = capitulo(s.nombre), por = van.length ? van : tanda.filter(a => cap && capitulo(a.nombre) === cap);
  return por.length === 1 ? por[0] : null;
}

function recibir(lista) {
  const mal = lista.filter(x => x.error).map(x => x.error);
  const pelis = lista.filter(x => !x.error && !x.suelto);
  tanda.push(...pelis);
  sinPeli.push(...lista.filter(x => x.suelto));
  if (tanda.length) for (const s of sinPeli.splice(0)) {
    const suya = deQuien(s) ?? (tanda.length === 1 ? tanda[0] : null);
    if (suya) { if (suya.nuevo) mal.push(`Solo cuadro uno por película: me quedo con «${s.nombre}».`); suya.suelto = s; suya.nuevo = true; } else mal.push(`${s.nombre}: no sé de qué película es. Suéltalo con ella sola.`);
  } else if (sinPeli.length) mal.push(`Ahora suelta también la película de «${sinPeli.at(-1).nombre}».`);
  avisar(...mal);
  if (tanda.length) pintarFicha();
}

function pintarFicha() {
  const uno = tanda.length === 1 ? tanda[0] : null, form = crear('form'), e = crear('div', 'ficha');
  const dicho = new FormData($('fichas').querySelector('form') ?? undefined);   // lo ya elegido no se pierde al soltar más
  const antes = k => dicho.get(k);
  const total = tanda.reduce((s, a) => s + a.duracion, 0), imagen = tanda.flatMap(a => a.subs).some(s => !s.texto) && !tanda.some(a => a.subs.some(s => s.texto));
  form.append(crear('h2', '', uno ? uno.nombre : `${tanda.length} archivos`),
    crear('p', 'datos', [dura(total), peso(tanda.reduce((s, a) => s + a.bytes, 0)), imagen && 'los subtítulos que trae son imagen: no puedo leerlos'].filter(Boolean).join(' / ')));

  const tengo = boton('Tengo un .srt desfasado', () => window.pywebview?.api?.elegir ? void fallar(window.pywebview.api.elegir(true).then(recibir)) : $('archivos').click());
  tengo.classList.add('tengo');
  tengo.hidden = !uno || Boolean(uno.suelto);
  form.append(tengo);

  // los que ya trae: sacarlos de ahí es mucho más rápido que escuchar
  const legibles = uno ? uno.subs.filter(s => s.texto && !s.parcial) : tanda.filter(a => a.sub !== null), conSrt = tanda.filter(a => a.suelto);
  const recien = tanda.some(a => a.nuevo);
  for (const a of tanda) a.nuevo = false;
  if (legibles.length || conSrt.length) {
    const cuadrar = conSrt.length && (recien || antes('fuente') === 'suelto'), oir = antes('fuente') === 'oir', dicha = uno && legibles.some(s => 's' + s.n === antes('fuente')) ? antes('fuente') : null;
    const puesta = cuadrar ? 'suelto' : !legibles.length || oir ? 'oir' : dicha ?? (uno ? uno.sub === null ? 'oir' : 's' + uno.sub : 'subs');
    const hay = uno ? legibles.map(s => ['s' + s.n, 'De los que trae: ' + describirSub(s)])
      : !legibles.length ? [] : [['subs', legibles.length < tanda.length ? `De los que trae (${legibles.length} de ${tanda.length})` : 'De los que trae cada una']];
    hay.push(['oir', uno || legibles.length === tanda.length ? 'Escuchando' : 'Escuchando todas']);
    if (conSrt.length) hay.unshift(['suelto', uno ? `Cuadrar «${uno.suelto.nombre}»` : `Cuadrar tus .srt (${conSrt.length} de ${tanda.length})`]);
    const lista = crear('select');   // hay películas con treinta idiomas
    lista.name = 'fuente';
    lista.ariaLabel = 'De dónde los saco';
    lista.append(...hay.map(([v, t]) => new Option(t, v, false, v === puesta)));
    form.append(grupo('De dónde los saco', ...(hay.length > 5 ? [lista] : hay.map(([v, t]) => opcion('radio', 'fuente', v, t, v === puesta)))));
  }

  // con varias pistas de audio hay que saber cuál es la original
  const idiomas = [...new Set(tanda.flatMap(a => a.pistas.map(p => p.idioma)).filter(Boolean))];
  let audio;
  if (uno ? uno.pistas.length > 1 : tanda.some(a => a.pistas.length > 1) && idiomas.length > 1) {
    form.append(audio = uno ? grupo('Qué audio escucho', ...uno.pistas.map(p => opcion('radio', 'pista', p.n, describir(p), String(p.n) === (antes('pista') ?? String(uno.elegida)))))
      : grupo('Qué audio escucho', opcion('radio', 'pista', '', 'El original de cada una', !antes('pista')), ...idiomas.map(i => opcion('radio', 'pista', i, nombreDe(i), antes('pista') === i))));
  }
  const habla = crear('select');
  habla.name = 'habla';
  habla.ariaLabel = 'Idioma en el que hablan';
  habla.append(new Option('Lo adivino yo', ''), ...sistema.habla.map(h => new Option(h.nombre, h.id)));
  habla.value = antes('habla') ?? '';
  const fh = crear('fieldset');
  const lh = crear('legend');
  fh.append(lh, habla);

  const idi = recien ? ['original'] : dicho.has('calidad') ? dicho.getAll('idiomas') : recuerdo('idiomas', ['es']), cal = antes('calidad') ?? recuerdo('calidad', 'buena');
  const dos = casillaDe('dos', 'Los dos a la vez, con el original encima', dicho.has('calidad') ? dicho.has('dos') : recuerdo('dos', false));
  form.append(fh, grupo('Subtítulos en', ...sistema.aTraducir.map(i => opcion('checkbox', 'idiomas', i.id, i.nombre, idi.includes(i.id))),
    opcion('checkbox', 'idiomas', 'original', 'El que hablen', idi.includes('original'))), dos);
  const sabidos = [...new Set(tanda.flatMap(a => a.nombres))], casilla = crear('input');
  const escritos = antes('nombres')?.split(',').map(x => x.trim()).filter(Boolean) ?? [];   // al soltar más, se suman los que ya se sabían de esas
  Object.assign(casilla, { type: 'text', name: 'nombres', maxLength: 2000, autocomplete: 'off', spellcheck: false, ariaLabel: 'Nombres que salen, separados por comas',
    defaultValue: [...new Set([...escritos, ...sabidos])].join(', ') });
  const fn = crear('fieldset');
  fn.append(crear('legend', '', 'Nombres que salen (si quieres)'), casilla, crear('p', 'nota', 'Personajes y sitios, con comas. Así los oigo mejor. Los que corrijas en «Dudas» me los apunto.'));
  form.append(fn);
  const gc = grupo('Calidad', ...sistema.calidades.map(c => opcion('radio', 'calidad', c.id, NOMBRES[c.id], c.id === cal))), nota = crear('p', 'nota');
  const comoLimpia = antes('limpia') ?? 'auto', limpia = grupo('Si la música o el ruido tapan las voces', ...[['auto', 'Lo decido yo'], ['si', 'Separar siempre'], ['no', 'No separar']].map(([v, n]) => opcion('radio', 'limpia', v, n, v === comoLimpia))), nota3 = crear('p', 'nota');
  limpia.append(nota3);
  gc.append(nota);
  const dentro = casillaDe('dentro', 'Meterlos dentro de una copia del vídeo (.mkv)', dicho.has('calidad') ? dicho.has('dentro') : recuerdo('dentro', false));
  dentro.hidden = !tanda.some(a => a.video);
  const dale = crear('button', 'lleno', `Subtitular${uno ? '' : ` los ${tanda.length}`} →`);
  const nota2 = crear('p', 'nota suelta'), original = form.querySelector('input[value=original] + span');
  form.append(gc, limpia, nota2, dentro, dale);

  const cambia = () => {
    const d = new FormData(form), c = sistema.calidades.find(x => x.id === d.get('calidad')), ids = d.getAll('idiomas');
    let baja = (c.bajado ? 0 : c.bytes) + (d.get('limpia') === 'si' && !sistema.voz.bajado ? sistema.voz.bytes : 0) + (sistema.faltaGrafica ? 1.2e9 : 0) + (sistema.traductor.bajado || !ids.some(i => i !== 'original') ? 0 : sistema.traductor.bytes);
    const cuadra = d.get('fuente') === 'suelto', deSubs = d.get('fuente')?.startsWith('s');
    const pista = cuadra ? conSrt.find(a => !a.suelto.idioma)?.suelto ?? conSrt[0].suelto : deSubs && uno ? uno.subs[+d.get('fuente').slice(1)] : null;
    const sinOir = deSubs && (uno || (cuadra ? conSrt : legibles).length === tanda.length);
    if (audio) audio.hidden = sinOir;
    gc.hidden = fn.hidden = limpia.hidden = sinOir;
    fh.hidden = sinOir && !(pista && !pista.idioma);
    const leer = pista && (uno || sinOir || !pista.idioma);   // si alguna se escucha, el idioma que se pide es el que hablan
    lh.textContent = leer ? 'En qué idioma están' : 'En qué idioma hablan';
    habla.options[0].text = leer ? 'Elígelo' : 'Lo adivino yo';
    original.textContent = leer ? 'Tal cual' : 'El que hablen';
    baja -= sinOir ? (c.bajado ? 0 : c.bytes) + (d.get('limpia') === 'si' && !sistema.voz.bajado ? sistema.voz.bytes : 0) : 0;
    nota2.hidden = !sinOir;
    dale.textContent = `${cuadra && sinOir ? 'Cuadrar' : 'Subtitular'}${uno ? '' : ` los ${tanda.length}`} →`;
    nota2.textContent = [cuadra ? 'Miro cuándo hablan y los pongo en su sitio. Tarda un momento y da igual el idioma.' : 'No hace falta escucharla: va mucho más rápido.', baja && ids.some(i => i !== 'original') && `La primera vez baja ${peso(baja)}.`].filter(Boolean).join(' ');
    nota.textContent = [
      { rapida: 'Para salir del paso: con acentos cerrados o mucho ruido se equivoca más.', buena: 'Casi tan fina como la mejor y mucho más rápida.', maxima: 'La que mejor oye, y la más lenta.' }[c.id],
      sistema.grafica ? 'Va con tu gráfica.' : 'Sin gráfica NVIDIA va con el procesador: tarda bastante más.',
      baja && `La primera vez baja ${peso(baja)}.`].filter(Boolean).join(' ');
    nota3.textContent = {
      auto: 'Los ratos que no oiga claros los repito sin la música. Si se oye todo bien, no tarda más.',
      si: `La escucho entera dos veces, la segunda sin la música: ${sistema.grafica ? 'separarla va con el procesador y puede tardar media película' : 'tarda casi el triple'}.`,
      no: 'La escucho una sola vez: más rápido, pero con música encima me equivoco más.' }[d.get('limpia')];
    dos.hidden = !ids.some(i => i !== 'original');
    dale.disabled = !ids.length || (pista && !pista.idioma && !habla.value);
  };
  form.onchange = cambia;
  form.onsubmit = async ev => {
    ev.preventDefault();
    const d = new FormData(form), idiomas = d.getAll('idiomas'), calidad = d.get('calidad'), van = tanda;
    if (d.get('fuente') !== 'suelto') recordar('idiomas', idiomas);   // lo de cuadrar es cosa de una vez
    recordar('calidad', calidad); recordar('dentro', d.has('dentro')); recordar('dos', d.has('dos'));
    vaciar();
    avisar();
    // en una tanda de varias series, a cada una lo que se escribió, menos lo que ya se sabía que era de otra
    const puestos = d.get('nombres').split(',').map(x => x.trim()).filter(Boolean), sinOir = fn.hidden;
    const nombresDe = a => puestos.filter(x => a.nombres.includes(x) || !sabidos.includes(x)).join(', ');
    for (const a of van) {
      const pista = uno ? Number(d.get('pista') ?? a.elegida) : a.pistas.find(p => d.get('pista') && p.idioma === d.get('pista'))?.n ?? a.elegida;
      const f = d.get('fuente'), suya = a.subs[a.sub]?.idioma;
      // en una tanda, «el que hablen» obliga a escuchar las que solo traigan otro idioma
      const suelto = f === 'suelto' ? a.suelto?.id : undefined;
      const sub = !f || f === 'oir' || suelto || (uno && f === 'suelto') ? null : uno ? +f.slice(1) : idiomas.includes('original') && suya !== a.pistas[pista].idioma ? null : a.sub;
      await fallar(api('/api/trabajos', 'POST', { archivo: a.id, pista, sub, suelto, habla: d.get('habla'), idiomas, calidad, dentro: d.has('dentro'), dos: d.has('dos'), limpia: d.get('limpia'), nombres: sinOir ? undefined : nombresDe(a) }));
    }
    await mirar();
    $('trabajos').lastElementChild?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  };
  const fuera = boton('Quitar', vaciar);
  fuera.classList.add('quitar');
  const conFoto = tanda.find(a => a.foto);
  if (conFoto) e.append(trama(conFoto.id)); else e.classList.add('sinfoto');
  e.append(form, fuera);
  $('fichas').replaceChildren(e);
  cambia();
}
function vaciar() { tanda = []; $('fichas').replaceChildren(); }
function trama(id) {
  const t = crear('div', 'trama'), i = crear('img');
  i.alt = '';
  i.src = '/api/foto/' + id;
  t.append(i);
  return t;
}

// ---- casillas ----
const casillas = new Map();
function casilla(t) {
  const e = crear('article', 'casilla');
  if (t.foto) e.append(trama(t.archivo));
  const h = crear('h3');
  h.append(crear('span', 'banda', t.nombre));
  const dicho = crear('p', 'dicho'), estado = crear('p', 'estado'), linea = crear('i', 'linea');
  dicho.append(crear('span', 'banda'));
  estado.append(crear('span', 'banda'));
  estado.role = 'status';
  e.append(h, dicho, crear('p', 'pct'), estado, crear('div', 'grupo'), linea);
  $('trabajos').append(e);
  return { e, botones: '' };
}
function frase(t) {
  if (t.estado === 'cola') return 'En cola';
  if (t.estado === 'cancelado') return 'Cancelado';
  if (t.estado === 'error') return t.error;
  if (t.estado === 'listo') return `Listo en ${dura(t.segundos)} / ${t.cuadre ? t.cuadre + ' /' : t.traia ? 'de los que traía en' : 'hablan en'} ${t.cuadre ? '' : t.hablado.toLowerCase() + ' / '}${t.hechos.map(h => h.endsWith('.mkv') ? 'copia .mkv' : t.cuadre ? h : h.split('.').slice(-2).join('.')).join(', ')} en «${t.carpeta}»`;
  const que = { preparando: 'Preparando el sonido…', cuadrando: 'Mirando cuándo hablan', sacando: 'Sacando los subtítulos que trae…', grafica: 'Bajando lo de tu gráfica NVIDIA, solo esta vez', bajando: 'Bajando el modelo, solo esta vez', escuchando: 'Escuchando', limpiando: 'Oyéndola otra vez, sin la música', repasando: 'Repasando lo dudoso', nombres: 'Buscando los nombres', traduciendo: 'Traduciendo', guardando: 'Guardando…' }[t.fase] ?? 'Preparando…';
  return que + (t.restante ? ` / quedan ${dura(t.restante)}` : '');
}
function pintar(t) {
  if (!casillas.has(t.id)) casillas.set(t.id, casilla(t));
  const c = casillas.get(t.id), q = s => c.e.querySelector(s), marcha = t.estado === 'marcha';
  q('.pct').hidden = !marcha || t.porcentaje === null;
  q('.pct').textContent = Math.floor(t.porcentaje ?? 0) + '%';
  q('.linea').style.width = (marcha && t.porcentaje || 0) + '%';
  q('.dicho').hidden = !marcha || !t.texto;
  q('.dicho span').textContent = t.texto ?? '';
  c.e.classList.toggle('larga', marcha);
  const f = frase(t);
  if (q('.estado span').textContent !== f) q('.estado span').textContent = f;
  const clave = t.estado + t.dudas.length;
  if (c.botones === clave) return;   // rehacerlos a cada vuelta se comería los clics
  c.botones = clave;
  const pide = (que, metodo = 'POST') => () => fallar(api(`/api/trabajos/${t.id}${que}`, metodo).then(mirar));
  const quitar = boton('Quitar', pide('', 'DELETE'));
  quitar.title = 'Lo quita de aquí, pero los subtítulos se quedan';
  q('.grupo').replaceChildren(...(t.estado === 'cola' || marcha ? [boton('Cancelar', pide('/cancelar'))]
    : t.estado === 'listo' ? [boton('Ver ▶', pide('/ver')), ...(sistema?.player ? [boton('Ver en Player', pide('/player'))] : []), boton('Carpeta', pide('/carpeta')), ...(t.dudas.length ? [boton(`Dudas (${t.dudas.length})`, () => fallar(verDudas(t)))] : []), quitar]
    : [boton('Reintentar', pide('/reintentar')), quitar]));
}
// ---- dudas: oír el trozo, corregirlo y guardarlo ----
const sonido = new Audio();
let dudosas, sonando, avisado;
const hora = s => [s / 3600, s / 60 % 60, s % 60].map(n => String(Math.floor(n)).padStart(2, '0')).join(':');
function decir(texto) {
  const p = $('dudas').querySelector('.dice');
  p.hidden = !texto;
  p.firstElementChild.textContent = texto ?? '';
}
function callar() {
  sonido.pause();
  URL.revokeObjectURL(sonido.src);
  if (sonando) sonando.textContent = '▶';
  sonando = null;
}
sonido.onended = callar;
async function oir(b, d) {
  const era = sonando === b;
  callar();
  if (era) return;
  sonando = b;
  b.textContent = '…';
  try {
    const r = await fetch(`/api/trabajos/${dudosas}/oir?ini=${d.ini}&fin=${d.fin}`);
    if (!r.ok) throw Error((await r.json().catch(() => null))?.error || 'Algo ha fallado.');
    const trozo = await r.blob();
    if (sonando !== b) return;   // mientras llegaba le ha dado a otro
    sonido.src = URL.createObjectURL(trozo);
    b.textContent = '■';
    await sonido.play();
  } catch (e) { if (sonando === b) { callar(); decir(e instanceof TypeError ? 'La app no responde. ¿Sigue abierta?' : e.message); } }
}
const tocados = () => [...$('dudas').querySelectorAll('textarea')].filter(x => x.value.trim() !== x.antes.texto);
function filaDuda(d) {
  const l = crear('li'), b = boton('▶', () => void oir(b, d)), caja = crear('div'), vale = boton('Está bien', async () => {
    if (tocados().some(x => l.contains(x))) return decir('Esta la has cambiado: dale a Guardar.');
    try { pintar(await api(`/api/trabajos/${dudosas}/dudas`, 'POST', { cambios: [], vistas: d.ts })); fuera(l); } catch (e) { decir(e.message); }
  });
  b.ariaLabel = `Oír ${hora(d.ini)}`;
  l.ts = d.ts;
  const arriba = crear('div', 'cabeza');
  arriba.append(b, crear('b', '', hora(d.ini)), vale);
  if (d.original) caja.append(crear('p', 'original', `He oído: ${d.original}`));
  if (!d.textos.length) caja.append(crear('p', 'original', d.texto));
  for (const x of d.textos) {
    const c = crear('textarea');
    Object.assign(c, { value: x.texto, antes: x, rows: 1, spellcheck: false, ariaLabel: `${x.nombre}, ${hora(d.ini)}`, oninput: () => { avisado = false; decir(); } });
    if (d.textos.length > 1) caja.append(crear('small', '', x.nombre));
    caja.append(c);
  }
  l.append(arriba, caja);
  return l;
}
function fuera(l) {
  if (l.contains(sonando)) callar();
  l.remove();
  if (!$('dudas').querySelector('li')) $('dudas').close();
}
async function verDudas(t) {
  const lista = await api(`/api/trabajos/${t.id}/dudas`);
  dudosas = t.id;
  avisado = false;
  $('dudas').querySelector('ol').replaceChildren(...lista.map(filaDuda));
  $('guardar').disabled = !lista.some(d => d.textos.length);
  decir($('guardar').disabled ? 'No encuentro los subtítulos, así que aquí no se pueden corregir.' : '');
  $('dudas').showModal();
}
$('guardar').onclick = async () => {
  const van = tocados(), filas = [...new Set(van.map(x => x.closest('li')))];
  if (!van.length) return decir('No has cambiado nada.');
  $('guardar').disabled = true;
  decir('Guardando…');
  try {
    const r = await api(`/api/trabajos/${dudosas}/dudas`, 'POST', { cambios: van.map(x => ({ ...x.antes, antes: x.antes.texto, texto: x.value })), vistas: filas.flatMap(l => l.ts) });
    pintar(r);
    const dicho = [van.length > 1 ? `Guardadas ${van.length}.` : 'Guardada.', r.aprendidos.length && `Me apunto para la próxima: ${r.aprendidos.join(', ')}.`].filter(Boolean).join(' ');
    decir(dicho);
    filas.forEach(fuera);
    if (!$('dudas').open && r.aprendidos.length) avisar(dicho);
  } catch (e) { decir(e.message); }
  $('guardar').disabled = false;
};
function salirDudas(ev) {
  ev.preventDefault();
  if (tocados().length && !avisado) { avisado = true; return decir('Hay cambios sin guardar. Dale otra vez si quieres salir sin ellos.'); }
  $('dudas').close();
}
$('salir').onclick = $('dudas').oncancel = salirDudas;
$('dudas').onclose = callar;

let reloj, activos = false;
async function mirar() {
  clearTimeout(reloj);
  const lista = await api('/api/trabajos').catch(() => null);
  if (lista) {
    for (const [id, c] of casillas) if (!lista.some(t => t.id === id)) { c.e.remove(); casillas.delete(id); }
    lista.forEach(pintar);
    const ahora = lista.some(t => ['cola', 'marcha'].includes(t.estado));
    if (activos && !ahora) sistema = await api('/api/estado').catch(() => sistema);   // ya hay modelos bajados
    activos = ahora;
  }
  clearTimeout(reloj);
  if (activos) reloj = setTimeout(mirar, lista ? 700 : 3000);
}

// ---- entrar archivos: en su ventana se sabe dónde están; en un navegador hay que copiarlos ----
async function subir(archivos) {
  $('elegir').disabled = true;
  const van = [];   // todos juntos: así se sabe qué subtítulos son de qué película
  for (const f of archivos) {
    avisar(`Cargando ${f.name}…`);
    await api('/api/subir?nombre=' + encodeURIComponent(f.name), 'POST', f).then(a => van.push(a), e => van.push({ error: `${f.name}: ${e.message}` }));
  }
  recibir(van);
  $('elegir').disabled = false;
}
$('elegir').onclick = () => {
  if (!window.pywebview?.api?.elegir) return $('archivos').click();
  void fallar(window.pywebview.api.elegir().then(recibir));
};
$('archivos').onchange = () => { const f = [...$('archivos').files]; $('archivos').value = ''; void subir(f); };
let encima = 0;
const soltar = si => { $('soltar').hidden = !si; if (!si) encima = 0; };
addEventListener('dragenter', e => { if (e.dataTransfer?.types.includes('Files')) { encima++; soltar(true); } });
addEventListener('dragleave', () => { if (--encima <= 0) soltar(false); });
addEventListener('dragover', e => e.preventDefault());
addEventListener('drop', e => {
  e.preventDefault();
  soltar(false);
  if (!window.pywebview) void subir([...e.dataTransfer.files]);   // si no, lo recoge Python, que ve la ruta (app.py, «soltado»)
});

// ---- versión nueva: se baja sola; aquí solo se avisa ----
async function mirarNovedad() {
  const { version: n, sola } = await api('/api/novedad').catch(() => null) ?? {};
  if (!n || $('novedad').querySelector('button').disabled) return;
  $('novedad').firstElementChild.textContent = `Hay versión nueva: ${n}. ${sola ? 'Se instala sola al cerrar' : 'No se ha podido instalar sola'}`;
  $('novedad').hidden = false;
}
$('novedad').lastElementChild.onclick = async ev => {
  const b = ev.currentTarget, antes = sistema.version;
  b.disabled = true;
  try { await api('/api/novedad', 'POST', {}); } catch (e) { b.disabled = false; return avisar(e.message); }
  $('novedad').firstElementChild.textContent = 'Instalando…';
  // en su ventana se cierra y se abre sola; en el navegador hay que esperar a que vuelva
  setInterval(async () => { const s = await api('/api/estado').catch(() => null); if (s && s.version !== antes) location.reload(); }, 1500);
};
void mirarNovedad();
setInterval(mirarNovedad, 60e3);

// ---- la carpeta vigilada ----
function pintarVigilar() {
  const v = sistema.vigilada;
  $('vigilar').textContent = !v.carpeta ? 'Vigilar una carpeta' : v.esta ? `Vigilando «${v.nombre}»` : `No encuentro «${v.nombre}»`;
  $('vigilar').title = v.carpeta ?? '';
}
$('vigilar').onclick = () => {
  const v = sistema.vigilada, d = $('vigilada'), form = d.querySelector('form'), idi = v.idiomas ?? recuerdo('idiomas', ['es']), cal = v.calidad ?? recuerdo('calidad', 'buena');
  form.carpeta.value = v.carpeta ?? '';
  form.querySelector('.fila button').hidden = !window.pywebview?.api?.elegir_carpeta;
  const dos = casillaDe('dos', 'Los dos a la vez, con el original encima', v.dos ?? recuerdo('dos', false));
  form.querySelector('.como').replaceChildren(
    grupo('Subtítulos en', ...sistema.aTraducir.map(i => opcion('checkbox', 'idiomas', i.id, i.nombre, idi.includes(i.id))), opcion('checkbox', 'idiomas', 'original', 'El que hablen', idi.includes('original'))), dos,
    grupo('Calidad', ...sistema.calidades.map(c => opcion('radio', 'calidad', c.id, NOMBRES[c.id], c.id === cal))),
    casillaDe('dentro', 'Meterlos dentro de una copia del vídeo (.mkv)', v.dentro ?? recuerdo('dentro', false)),
    ...(sistema.hayFondo ? [casillaDe('fondo', 'En segundo plano: arranco con Windows y sigo junto al reloj aunque cierres', v.fondo ?? false)] : []));
  form.onchange = () => { dos.hidden = !new FormData(form).getAll('idiomas').some(i => i !== 'original'); };
  form.onchange();
  form.querySelector('.grupo .lleno').textContent = v.carpeta ? 'Guardar' : 'Vigilar';
  $('novigilar').hidden = !v.carpeta;
  decirVigilada();
  d.showModal();
};
function decirVigilada(texto) {
  const p = $('vigilada').querySelector('.dice');
  p.hidden = !texto;
  p.firstElementChild.textContent = texto ?? '';
}
async function ponerVigilada(datos) {
  try {
    sistema.vigilada = await api('/api/vigilada', 'POST', datos);
    pintarVigilar();
    $('vigilada').close();
  } catch (e) { decirVigilada(e.message); }
}
$('vigilada').querySelector('form').onsubmit = ev => {
  ev.preventDefault();
  const d = new FormData(ev.currentTarget);
  if (!d.get('carpeta').trim()) return decirVigilada('Dime qué carpeta.');
  void ponerVigilada({ carpeta: d.get('carpeta'), idiomas: d.getAll('idiomas'), calidad: d.get('calidad'), dos: d.has('dos'), dentro: d.has('dentro'), fondo: d.has('fondo') });
};
$('vigilada').querySelector('.fila button').onclick = async () => { const c = await window.pywebview.api.elegir_carpeta(); if (c) $('vigilada').querySelector('form').carpeta.value = c; };
$('novigilar').onclick = () => ponerVigilada({ carpeta: '' });
$('salirvigilada').onclick = () => $('vigilada').close();

// ---- cerrar con trabajo a medias: lo pide la ventana (app.py, «al_cerrar») ----
const cerrar = () => fallar(api('/api/cerrar', 'POST', {}));
function preguntarCierre() {
  if ($('cierre').open) return void cerrar();   // ha vuelto a darle a la X
  $('cierre').showModal();
}
$('seguir').onclick = () => $('cierre').close();
$('cerrar').onclick = cerrar;

// ---- lo que ha cambiado: sale una sola vez tras actualizarse ----
function contarCambios(lineas) {
  if (!lineas.length) return;
  $('cambios').querySelector('ul').replaceChildren(...lineas.map(l => crear('li', '', l)));
  $('cambios').showModal();
  const vistas = () => void api('/api/novedades', 'POST', {}).catch(() => {});
  if (sistema.escondida) $('cambios').addEventListener('close', vistas, { once: true });   // aún no hay nadie mirando
  else vistas();
}

$('elegir').disabled = $('vigilar').disabled = true;
fallar(api('/api/estado').then(s => { sistema = s; pintarVigilar(); $('vigilar').disabled = false; $('version').textContent = 'v' + s.version; $('version').hidden = !s.version; contarCambios(s.novedades); $('elegir').disabled = false; void recoger(); return mirar(); }));

// ---- lo que llega del clic derecho en el Explorador ----
async function recoger() {
  const todo = await api('/api/entrantes', 'POST', {}).catch(() => []), van = todo.filter(x => !x.trabajo);
  if (van.length < todo.length) void mirar();   // ha llegado algo a la carpeta vigilada
  if (van.length) { recibir(van); $('fichas').scrollIntoView({ behavior: 'smooth', block: 'nearest' }); }
  setTimeout(recoger, 1000);
}
