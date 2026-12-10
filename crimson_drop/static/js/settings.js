// Panel de ajustes (diálogo nativo <dialog>) e indicador del estado del motor.

import { api } from './api.js';
import { on, setSetting, state } from './store.js';
import { $, $$, h, setText, toast } from './util.js';

let dialog;

export function initSettings() {
  dialog = $('#settings');
  $('#btn-settings').addEventListener('click', () => {
    syncForm();
    dialog.showModal();
  });
  // Clic fuera del panel = cerrar
  dialog.addEventListener('click', (event) => { if (event.target === dialog) dialog.close(); });

  for (const el of $$('[data-setting]', dialog)) {
    const eventName = el.type === 'range' ? 'input' : 'change';
    el.addEventListener(eventName, () => {
      const key = el.dataset.setting;
      let value = el.type === 'checkbox' ? el.checked : el.value;
      if (key === 'parallel') {
        value = Number(value);
        $('#parallel-out').value = value;
        api.post('/api/settings', { parallel: value }).catch(() => {});
      }
      setSetting(key, value);
    });
  }
  $('#btn-update-engine').addEventListener('click', updateEngine);
  on('settings', (key) => { if (dialog.open && (key === 'mp3Quality' || key === 'mp4Quality')) syncForm(); });
}

function syncForm() {
  for (const el of $$('[data-setting]', dialog)) {
    const value = state.settings[el.dataset.setting];
    if (el.type === 'checkbox') el.checked = !!value;
    else el.value = String(value);
  }
  $('#parallel-out').value = state.settings.parallel;
  renderEngineInfo();
}

export function setEngine(engine) {
  state.engine = engine;
  const chip = $('#engine-chip');
  const text = $('#engine-text');
  let mode = 'loading';
  let label = 'Encendiendo motor…';
  if (engine.ready) {
    if (engine.ffmpeg === false) { mode = 'warn'; label = 'Falta ffmpeg'; }
    else if (!engine.js?.length) { mode = 'warn'; label = 'Instala Node.js o Deno'; }
    else { mode = 'ready'; label = 'Motor listo'; }
  }
  chip.dataset.state = mode;
  setText(text, label);
  chip.title = engine.ready
    ? `yt-dlp ${engine.ytdlp} · ffmpeg ${engine.ffmpeg ? 'OK' : 'no encontrado'} · JS: ${engine.js?.join(', ') || 'ninguno'}`
    : 'Cargando yt-dlp…';
  if (mode === 'warn' && !setEngine.warned) {
    setEngine.warned = true;
    toast(engine.ffmpeg === false
      ? 'No encontré ffmpeg: reinstala las dependencias (pip install -r requirements.txt).'
      : 'YouTube necesita Node.js o Deno instalado para descargar. Instálalo y reinicia la app.', { type: 'error', timeout: 9000 });
  }
  if (dialog?.open) renderEngineInfo();
}

function renderEngineInfo() {
  const e = state.engine || {};
  const cell = (label, value, bad = false) => h('div', null, h('span', { text: label }), h('b', { class: bad ? 'bad' : '', text: value }));
  $('#engine-info').replaceChildren(
    cell('yt-dlp', e.ytdlp || '…'),
    cell('ffmpeg', e.ready ? (e.ffmpeg ? 'Listo' : 'Falta') : '…', e.ready && !e.ffmpeg),
    cell('Runtime JS', e.ready ? (e.js?.join(', ') || 'Falta') : '…', e.ready && !e.js?.length),
    cell('Python', e.python || '…'),
  );
}

async function updateEngine() {
  const btn = $('#btn-update-engine');
  const label = btn.lastChild;
  btn.disabled = true;
  label.textContent = 'Actualizando…';
  try {
    const res = await api.post('/api/engine/update', {}, { timeout: 330000 });
    toast(res.restart
      ? `Motor actualizado a ${res.version}. Cierra y vuelve a abrir Crimson Drop para usarlo.`
      : `Ya tienes la última versión (${res.version}).`, { type: 'ok', timeout: 7000 });
  } catch (err) {
    toast(err.message, { type: 'error' });
  } finally {
    btn.disabled = false;
    label.textContent = 'Actualizar';
  }
}

