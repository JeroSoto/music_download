// Arranque: conecta los módulos, abre el canal de eventos y los atajos globales.

import { api, connectEvents } from './api.js';
import { state } from './store.js';
import { applyJob, hydrate, initQueue, startDownloads } from './queue.js';
import { focusOmnibox, handleText, initFinder } from './finder.js';
import { initDest, setDrives } from './dest.js';
import { initSettings, setEngine } from './settings.js';
import { $, isEditable } from './util.js';

initQueue();
initDest();
initFinder();
initSettings();
initGlobalInput();
rememberWindow();
connect();

function connect() {
  const offline = $('#offline');
  let offlineTimer = 0;
  connectEvents({
    hello(data) {
      state.defaultDir = data.defaultDir;
      setEngine(data.engine);
      setDrives(data.drives);
      hydrate(data.jobs);
      state.hydrated = true;
    },
    job: applyJob,
    drives: setDrives,
    engine: setEngine,
  }, {
    onOpen() {
      clearTimeout(offlineTimer);
      offline.hidden = true;
      state.online = true;
    },
    onError() {
      state.online = false;
      clearTimeout(offlineTimer);
      offlineTimer = setTimeout(() => { if (!state.online) offline.hidden = false; }, 1500);
    },
  });
}

/** La ventana recuerda tamaño y posición: la próxima vez abre igual que la dejaste. */
function rememberWindow() {
  if (!new URLSearchParams(location.search).has('app')) return; // solo la ventana propia, no una pestaña
  let last = '';
  const read = () => ({
    w: window.outerWidth,
    h: window.outerHeight,
    x: window.screenX,
    y: window.screenY,
    max: window.outerWidth >= screen.availWidth && window.outerHeight >= screen.availHeight,
  });
  const save = (keepalive = false) => {
    const geo = read();
    if (geo.w < 200 || geo.h < 200) return;
    const key = JSON.stringify(geo);
    if (key === last) return;
    last = key;
    api.post('/api/window', geo, { keepalive, timeout: 5000 }).catch(() => {});
  };
  let timer = 0;
  window.addEventListener('resize', () => { clearTimeout(timer); timer = setTimeout(save, 800); });
  setInterval(save, 5000); // mover la ventana no dispara ningún evento
  window.addEventListener('pagehide', () => save(true));
  last = JSON.stringify(read()); // no guardar el tamaño con que se abrió
}

function initGlobalInput() {
  // Ctrl+V en cualquier parte de la ventana (fuera de un campo de texto)
  document.addEventListener('paste', (event) => {
    if (isEditable(event.target)) return;
    const text = event.clipboardData?.getData('text');
    if (text?.trim()) {
      event.preventDefault();
      handleText(text);
    }
  });

  document.addEventListener('keydown', (event) => {
    const editing = isEditable(event.target);
    if ((event.key === '/' && !editing) || ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k')) {
      event.preventDefault();
      focusOmnibox();
    } else if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
      event.preventDefault();
      startDownloads();
    }
  });

  // Arrastrar y soltar enlaces desde el navegador
  const overlay = $('#drop-overlay');
  const hasLink = (e) => [...(e.dataTransfer?.types || [])].some((t) => t === 'text/uri-list' || t === 'text/plain');
  let depth = 0;
  window.addEventListener('dragenter', (e) => {
    if (!hasLink(e)) return;
    depth++;
    overlay.hidden = false;
  });
  window.addEventListener('dragleave', () => {
    depth = Math.max(0, depth - 1);
    if (!depth) overlay.hidden = true;
  });
  window.addEventListener('dragover', (e) => { if (hasLink(e)) e.preventDefault(); });
  window.addEventListener('drop', (e) => {
    e.preventDefault();
    depth = 0;
    overlay.hidden = true;
    const text = e.dataTransfer.getData('text/uri-list') || e.dataTransfer.getData('text/plain');
    if (text) handleText(text);
  });
}
