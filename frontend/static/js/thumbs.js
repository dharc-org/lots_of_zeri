/* thumbs.js — miniature IIIF caricate nel browser via /api/thumbs (liste e dettaglio).
   Uso: elementi con data-thumb-uri="<uri ZAC>" + hydrateThumbs(scope). */
/* ── Idratazione thumbnail: lazy (viewport), dedup per URI, coda a batch ── */
const THUMB_BATCH       = 3;   // URI per richiesta /api/thumbs
const THUMB_CONCURRENCY = 1;   // richieste in volo contemporaneamente
const thumbResolved = new Map();   // uri → {thumb, cover} | null
const thumbNodes    = new Map();   // uri → Set<node> (lista + griglia)
const thumbQueue    = [];          // uri in attesa (FIFO)
const thumbQueued   = new Set();   // uri in coda o in volo
let   thumbInflight = 0;

function applyThumb(n, t) {
  n.dataset.thumbDone = '1';
  if (!t) return;
  const inCover = !!n.closest('.card-cover');
  const src = inCover ? t.cover : t.thumb;
  if (!src) return;
  const img = document.createElement('img');
  img.src = src; img.loading = 'lazy'; img.decoding = 'async';
  img.className = inCover ? 'cover-img' : 'thumb-img';
  n.replaceChildren(img);
}

const thumbObserver = new IntersectionObserver((entries) => {
  for (const e of entries) {
    if (!e.isIntersecting) continue;
    const n = e.target, uri = n.dataset.thumbUri;
    thumbObserver.unobserve(n);
    if (thumbResolved.has(uri)) { applyThumb(n, thumbResolved.get(uri)); continue; }
    if (!thumbQueued.has(uri)) { thumbQueued.add(uri); thumbQueue.push(uri); }
  }
  pumpThumbs();
}, { rootMargin: '200px 0px' });

function pumpThumbs() {
  while (thumbInflight < THUMB_CONCURRENCY && thumbQueue.length) {
    const batch = thumbQueue.splice(0, THUMB_BATCH);
    thumbInflight++;
    fetchThumbs(batch).finally(() => { thumbInflight--; pumpThumbs(); });
  }
}

async function fetchThumbs(uris) {
  const qs = uris.map(u => 'uris=' + encodeURIComponent(u)).join('&');
  let map = {};
  try {
    const r = await fetch((window.BASE_PATH || '') + '/api/thumbs?' + qs);
    if (!r.ok) throw new Error(r.status);
    map = await r.json();
  } catch (e) { /* placeholder resta; nessun retry automatico */ }
  for (const u of uris) {
    const t = map[u] || null;
    thumbResolved.set(u, t);
    thumbQueued.delete(u);
    for (const n of (thumbNodes.get(u) || [])) { thumbObserver.unobserve(n); applyThumb(n, t); }
  }
}

function hydrateThumbs(scope = document) {
  scope.querySelectorAll('[data-thumb-uri]:not([data-thumb-obs])').forEach(n => {
    n.dataset.thumbObs = '1';
    const uri = n.dataset.thumbUri;
    if (!uri) return;
    if (!thumbNodes.has(uri)) thumbNodes.set(uri, new Set());
    thumbNodes.get(uri).add(n);
    if (thumbResolved.has(uri)) applyThumb(n, thumbResolved.get(uri));
    else thumbObserver.observe(n);
  });
}
