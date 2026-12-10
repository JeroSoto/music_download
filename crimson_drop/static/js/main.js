// Arranque: conecta los módulos, abre el canal de eventos y los atajos globales.

import { connectEvents } from './api.js';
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
