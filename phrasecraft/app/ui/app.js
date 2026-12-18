'use strict';
const $ = s => document.querySelector(s);
/* ---------------- language: every text goes through L('French text', {vars}); ui/i18n/<lang>.json maps the French
   text to its translation (same files as the engine's messages). Missing translation: French. ---------------- */
const ST0 = (() => { try { const x = new XMLHttpRequest(); x.open('GET', '/api/settings', false); x.send(); return JSON.parse(x.responseText); } catch (e) { return {}; } })();
const LANG = ST0.lang || 'fr', CUE = ST0.cue_current || {outro: 'FIN'};
const DICT = (() => { if (LANG === 'fr') return {}; try { const x = new XMLHttpRequest(); x.open('GET', `/ui/i18n/${LANG}.json`, false); x.send(); return JSON.parse(x.responseText); } catch (e) { return {}; } })();
const L = (fr, v) => { let t = DICT[fr] || fr; if (v) t = t.replace(/\{(\w+)\}/g, (m, k) => v[k] ?? m); return t; };
const many = n => LANG === 'fr' ? n > 1 : n !== 1;   // plural rule: French '0 morceau', English '0 tracks'
const COLON = LANG === 'fr' ? ' : ' : ': ';            // French puts a space before the colon
const LOCALE = {fr: 'fr-FR', en: 'en-GB', es: 'es-ES'}[LANG] || 'fr-FR';
document.documentElement.lang = LANG;
/* static texts of index.html: text nodes, titles and placeholders translated once */
function translatePage(root) {
  if (LANG === 'fr') return;
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n; (n = w.nextNode());) { const k = n.nodeValue.trim(); if (k && DICT[k]) n.nodeValue = n.nodeValue.replace(k, DICT[k]); }
  root.querySelectorAll('[title],[placeholder]').forEach(e => { for (const a of ['title', 'placeholder']) { const k = e.getAttribute(a); if (k && DICT[k]) e.setAttribute(a, DICT[k]); } });
}
translatePage(document.body);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
/* anything that takes more than half a second shows a moving bar at the top + what is being done */
const BUSY_TXT = {'/api/status': L('Lecture des morceaux…'), '/api/tracks': L('Lecture des caisses…'), '/api/crates': L('Lecture des caisses…'),
  '/api/preview': L('Préparation de l’aperçu…'), '/api/history': L('Lecture de l’historique…'), '/api/undo': L('Restauration des fichiers…'),
  '/api/ready': L('Recherche des morceaux à écrire…'), '/api/backups': L('Lecture des sauvegardes…'), '/api/backup_files': L('Lecture de la sauvegarde…'),
  '/api/validate': L('Validation du START…'), '/api/grid': L('Recalage de la grille…'), '/api/wipe': L('Effacement des cues…'),
  '/api/new': L('Recherche des morceaux à analyser…'), '/api/accept': L('Enregistrement…'), '/api/corrections': L('Lecture des corrections…')};
const QUIET = new Set(['/api/progress']);
const busyNow = new Map(); let busyT = null;
function busyShow() {
  const el = document.getElementById('busyTop'); if (!el) return;
  if (!busyNow.size) { el.className = 'hidden'; return; }
  const txt = [...busyNow.values()].pop();
  el.className = ''; el.querySelector('span').textContent = txt;
}
const api = async (path, body) => {
  const key = Symbol(), base = path.split('?')[0], quiet = QUIET.has(base);
  if (!quiet) setTimeout(() => { if (busyNow.has(key) || !pending.has(key)) return; busyNow.set(key, BUSY_TXT[base] || L('Un instant…')); busyShow(); }, 500);
  pending.add(key);
  try {
    const r = await fetch(path, body === undefined ? {} : {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || r.statusText);
    return j;
  } finally { pending.delete(key); if (busyNow.delete(key)) busyShow(); }
};
const pending = new Set();
const toAnalyse = r => r && r.analysis !== 'ok' && !r.missing && r.writable;   // M4A, OGG…: listed, never analysed
const fmtOf = p => (p.split('.').pop() || '').toUpperCase();
const fmtT = s => { s = Math.max(0, Math.round(s)); const h = Math.floor(s/3600), m = Math.floor(s%3600/60), x = s%60;
  return h ? `${h} h ${String(m).padStart(2,'0')}` : `${m}:${String(x).padStart(2,'0')}`; };

// section palette: intro/outro blue, verse teal, chorus purple, bridge orange, break grey...
const SEC = {intro:['#2f7be0',L('Intro')], verse:['#1fa59a',L('Couplet')], chorus:['#8a4de8',L('Refrain')], bridge:['#ec8a1c',L('Pont')],
  inst:['#4cb944',L('Instru')], solo:['#e3c21b',L('Solo')], break:['#8c929b',L('Break')], outro:['#2f7be0',L('Outro')]};

const S = {rows:new Map(), filter:'all', checked:new Set(), cur:null, prog:{done:{}}, pv:null, starts:{},
  excl:{}, view:null, pick:false};   // excl: path -> Set(ms) of proposed cues switched off; view: zoom {t0,t1}

/* ---------------- dialogs ---------------- */
function dialog(html, buttons) {
  return new Promise(res => {
    $('#dlgBody').innerHTML = html;
    $('#dlgMenu').innerHTML = buttons.map((b, i) => `<button value="${i}" class="${b[1]||''}">${esc(b[0])}</button>`).join('');
    const d = $('#dlg');
    d.onclose = () => res(d.returnValue === '' ? -1 : +d.returnValue);
    d.showModal();
    $('#dlgMenu button:last-child')?.focus();            // Enter = the main action, no focus ring on the content
  });
}
const info = html => dialog(html, [[L('OK'),'primary']]);

/* ---------------- crates ---------------- */
async function loadCrates() {
  const cr = await api('/api/crates');            // already in Serato's sidebar order
  const root = {kids: new Map()};
  for (const c of cr) {                           // nested tree on '%%', any depth; parents can be crates too
    let node = root;
    for (const part of c.parts) {
      if (!node.kids.has(part)) node.kids.set(part, {kids: new Map()});
      node = node.kids.get(part);
    }
    node.crate = c;
  }
  const box = (c, label) => `<input type="checkbox" value="${esc(c.id)}"><span>${esc(label)}</span><span class="n">${c.n}</span>`;
  // keep what the user had open / checked (also across launches): reloading must not fold everything again
  const wasOpen = new Set(JSON.parse(localStorage.getItem('dz-open') || '[]'));
  document.querySelectorAll('#crates details[open]').forEach(d => wasOpen.add(d.dataset.k));
  const wasChecked = new Set([...document.querySelectorAll('#crates input:checked')].map(i => i.value));
  const html = (node, depth, path = '') => [...node.kids].map(([label, k]) => {
    const key = path ? path + '%%' + label : label;
    const pad = `style="padding-left:${6 + depth * 14}px"`;
    if (!k.kids.size) return `<label class="crate${k.crate.smart ? ' smart' : ''}" ${pad} data-name="${esc(k.crate.id.toLowerCase())}">${box(k.crate, label)}</label>`;
    const head = k.crate ? `<label class="crate inner" data-name="${esc(k.crate.id.toLowerCase())}">${box(k.crate, label)}</label>` : `<span>${esc(label)}</span>`;
    return `<details data-k="${esc(key)}" ${wasOpen.has(key) ? 'open' : ''}><summary ${pad}>${head}</summary>${html(k, depth + 1, key)}</details>`;
  }).join('');
  $('#crates').innerHTML = html(root, 0);
  S.noCrates = !cr.some(c => c.parts[0] !== 'PhraseCraft');      // only PhraseCraft's own crates, or nothing at all
  S.libOk = !S.noCrates || (await api('/api/version')).serato_ok;
  if (S.noCrates) $('#crates').insertAdjacentHTML('afterbegin', libraryHelp(S.libOk));
  $('#empty p').textContent = S.noCrates ? L(S.libOk ? 'Commence par créer une caisse dans Serato.' : 'Commence par installer Serato DJ Pro.')
    : L('Coche une caisse à gauche, puis clique sur « Charger les caisses cochées ».');
  document.querySelectorAll('#crates input[type=checkbox]').forEach(i => { if (wasChecked.has(i.value)) i.checked = true; });
  $('#bLoadCrates').disabled = !$('#crates input:checked');
  $('#crates').addEventListener('toggle', () => localStorage.setItem('dz-open',
    JSON.stringify([...document.querySelectorAll('#crates details[open]')].map(d => d.dataset.k))), true);
  $('#crates').onchange = () => $('#bLoadCrates').disabled = !$('#crates input:checked');
}
/* no Serato library, or a library without any crate: say what to do instead of an empty panel */
function libraryHelp(found) {
  return found
    ? `<div class="libHelp"><b>${L('Aucune caisse dans Serato')}</b>
        <p>${L('PhraseCraft analyse les morceaux rangés dans tes caisses Serato.')}</p>
        <p>${L('Dans Serato, crée une ou plusieurs caisses et glisses-y tes morceaux. Elles apparaîtront ici.')}</p>
        <button type="button" data-lib="reload">${L('Actualiser')}</button></div>`
    : `<div class="libHelp"><b class="bad">${L('Serato introuvable')}</b>
        <p>${L('PhraseCraft ne trouve pas de bibliothèque Serato sur ce Mac.')}</p>
        <p>${L('Installe Serato DJ Pro et ouvre-le une fois. Si ta bibliothèque est ailleurs (disque externe, dossier déplacé), choisis son dossier _Serato_.')}</p>
        <button type="button" data-lib="pick">${L('Choisir le dossier…')}</button> <button type="button" data-lib="reload">${L('Actualiser')}</button></div>`;
}
async function pickSerato() {                     // Finder folder picker; true when a library was chosen
  const r = await api('/api/pick_serato', {});
  if (r.cancelled) return false;
  if (r.error) { await info(`<h3>${L('Serato introuvable')}</h3><p>${esc(r.error)}</p>`); return false; }
  return true;
}
document.addEventListener('click', async e => {
  const b = e.target.closest('[data-lib]'); if (!b) return;
  if (b.dataset.lib === 'pick' && !await pickSerato()) return;
  loadCrates().catch(ex => info(esc(ex.message)));
});
window.addEventListener('focus', () => { if (S.noCrates) loadCrates().catch(() => {}); });   // back from Serato: new crates show up
$('#crateFilter').oninput = e => {
  const q = e.target.value.toLowerCase();
  document.querySelectorAll('label.crate').forEach(l => l.style.display = !q || l.dataset.name.includes(q) ? '' : 'none');
  document.querySelectorAll('#crates details').forEach(d => { if (q) d.open = !!d.querySelector('label.crate:not([style*="none"])'); });
};
$('#bLoadCrates').onclick = async () => {
  const ids = [...document.querySelectorAll('#crates input:checked')].map(i => i.value);
  S.loaded = ids;                                 // remembered: PhraseCraft crates are re-read after each action
  busy('#bLoadCrates', L('Lecture…'), async () => addRows(await api('/api/tracks', {crates: ids})));
};
$('#bNew').onclick = () => busy('#bNew', L('Recherche…'), async () => {
  if (S.noCrates && !S.libOk) return info(`<h3>${L('Serato introuvable')}</h3><p>${L('Installe Serato DJ Pro et ouvre-le une fois. Si ta bibliothèque est ailleurs (disque externe, dossier déplacé), choisis son dossier _Serato_ dans ⚙︎ Réglages.')}</p>`);
  if (S.noCrates) return info(`<h3>${L('Aucune caisse à analyser')}</h3><p>${L('PhraseCraft analyse les morceaux rangés dans tes caisses Serato. Dans Serato, crée une ou plusieurs caisses et glisses-y tes morceaux.')}</p>`);
  const r = await api('/api/new');
  if (!r.length) info(`<h3>${L('Rien à analyser')}</h3><p>${L('Tous les morceaux des caisses choisies sont déjà analysés. Tu peux changer ces caisses dans ⚙︎ Réglages.')}</p>`);
  else addRows(r, true);
});
async function busy(sel, txt, fn) {
  const b = $(sel), t = b.textContent; b.disabled = true; b.textContent = txt;
  try { await fn(); } catch (e) { info(esc(e.message)); } finally { b.textContent = t; b.disabled = false; }
}

/* ---------------- list ---------------- */
function addRows(list, check) {
  for (const r of list) { S.rows.set(r.path, r); if (check) S.checked.add(r.path); }
  render();
}
$('#bClear').onclick = () => { S.rows.clear(); S.checked.clear(); render(); };
const FILTERS = [['all',L('Tous')], ['todo',L('À analyser')], ['ok',L('Analysés')], ['towrite',L('À écrire')], ['start',L('START à valider')], ['error',L('Erreurs')]];
/* search in the loaded list: every word must appear in the title or the folder/crate (accents and case ignored) */
const fold = t => (t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
function matchSearch(r) {
  if (!S.q?.length) return true;
  const h = fold(r.title + ' ' + (r.where || '') + ' ' + r.path.split('/').pop());
  return S.q.every(w => h.includes(w));
}
/* what PhraseCraft writes on this track, as the column shows it: exits after the START (one chosen in the app counts),
   the full structure, or a countdown without START. None while there is nothing to write yet (not analysed, no grid). */
const writeKind = r => r.missing || !r.writable || r.nogrid || r.analysis === 'error' || (r.analysis !== 'ok' && !r.written) ? null   // same rule as the column
  : S.starts[r.path] || r.mode === 'sorties' ? 'sorties' : r.mode === 'structure' ? 'structure' : 'bars';
const KIND_RANK = {sorties: 0, structure: 1, bars: 2};
function sortRows(vis) {           // stable: tracks of the same kind keep the crate order
  if (!S.sort) return vis;
  const rank = r => { const k = KIND_RANK[writeKind(r)]; return k === undefined ? 99 : S.sort * k; };   // nothing to write yet: always last
  return vis.map((r, i) => [r, i]).sort((a, b) => rank(a[0]) - rank(b[0]) || a[1] - b[1]).map(x => x[0]);
}
/* a track shown under the current filter stays in the list (dimmed) when a change made in the app takes it out of the
   filter (START chosen, cues written…): it never vanishes under the user's eyes. Changing the filter, the menu or
   the search, or clicking the active filter again, refreshes the list. */
const filterKey = () => [S.filter, S.kind || '', (S.q || []).join(' '), S.refreshN || 0].join('|');
function visible(r) {
  if (match(r)) return true;
  if (S.shownKey !== filterKey()) return false;
  return S.shown?.has(r.path) || false;
}
const visRows = () => sortRows([...S.rows.values()].filter(visible));
function match(r) {
  const f = S.filter;
  if (!matchSearch(r)) return false;
  if (S.kind && writeKind(r) !== S.kind) return false;
  return f === 'all' || (f === 'todo' && toAnalyse(r)) || (f === 'ok' && r.analysis === 'ok') ||
    (f === 'error' && r.analysis === 'error') || (f === 'towrite' && r.analysis === 'ok' && r.writable && !r.written && !r.nogrid) ||
    (f === 'start' && r.analysis === 'ok' && r.writable && !r.nogrid && ((r.mode === 'structure' && !r.perso && !r.written) || r.auto_start)) ||
    (f === 'nogrid' && noGrid(r));
}
function anaCell(r) {
  const p = S.prog;
  if (p.current === r.path) return `<div class="bar"><i style="width:${p.pct}%"></i><span>${Math.round(p.pct)} % · ${esc(L(p.stage))}</span></div>`;
  if ((p.queue || []).includes(r.path)) return `<span class="tag wait">${L('en attente')}</span>`;
  if (r.missing) return `<span class="tag err">${L('fichier introuvable')}</span>`;
  if (!r.writable) return `<span class="tag unsup" title="${L('PhraseCraft lit et écrit les MP3, FLAC, WAV et AIFF. Ce format n’est pas pris en charge : le morceau reste tel quel.')}">${L('{f} : pas pris en charge', {f: esc(fmtOf(r.path))})}</span>`;
  if (p.done[r.path] === 'stopped' && r.analysis !== 'ok') return `<span class="tag todo">${L('arrêté')}</span>`;
  if (p.done[r.path] === 'error' && r.analysis !== 'ok') return `<span class="tag err" title="${L('Détails : ⚙︎ Réglages › Journaux techniques')}">${L('analyse en échec')}</span>`;
  return {ok:`<span class="tag ok">${L('analysé')}</span>`, error:`<span class="tag err">${L('analyse en échec')}</span>`, todo:`<span class="tag todo">${L('à analyser')}</span>`}[r.analysis] || '';
}
/* after any write: statuses, crate counts, and what left / entered the loaded PhraseCraft crates */
async function afterAction(paths) {
  const g = $('#global'), was = g.textContent;
  if (!was) g.textContent = L('Actualisation…');           // never an old state shown without saying so
  try { await afterActionInner(paths); } finally { if (g.textContent === L('Actualisation…')) g.textContent = ''; }
}
async function afterActionInner(paths) {
  await refresh(paths);
  await loadCrates().catch(() => {});
  const dz = (S.loaded || []).filter(id => id.startsWith('PhraseCraft'));
  if (!dz.length) return;
  const now = await api('/api/tracks', {crates: dz}), inNow = new Set(now.map(r => r.path));
  const dzNames = new Set(dz.map(id => id.split('%%').pop()));
  for (const r of S.rows.values()) if (dzNames.has(r.where)) r.resolved = !inNow.has(r.path);   // only rows from PhraseCraft crates
  for (const r of now) if (!S.rows.has(r.path)) S.rows.set(r.path, r); else S.rows.get(r.path).where = r.where;  // newly to check
  render();
}
/* not analysed in Serato yet (no grid): PhraseCraft can analyse it, but places cues only on Serato's grid */
const noGrid = r => !r.missing && r.writable && r.nogrid;
const gridTodoN = () => [...S.rows.values()].filter(noGrid).length;
function gridTodo() {
  const box = $('#gridTodo'), n = [...S.rows.values()].filter(noGrid).length;
  clearTimeout(S.gridT);
  if (n) {
    box.className = '';
    box.innerHTML = `<span class="txt"><b>${L(n > 1 ? '{n} morceaux ne sont pas encore analysés dans Serato.' : '{n} morceau n’est pas encore analysé dans Serato.', {n})}</b>
      ${L('PhraseCraft place les cues sur la grille de Serato. Dans Serato, sélectionne la caisse, clique sur « Analyze Files », puis ferme Serato. PhraseCraft les reprend tout seul. Tu peux lancer l’analyse PhraseCraft en attendant.')}</span>
      <button id="bNoGrid" class="small">${L('Voir ces morceaux')}</button>`;
    $('#bNoGrid').onclick = () => { S.filter = 'nogrid'; render(); };
  } else if (S.noGridSeen) {
    box.className = 'done'; box.innerHTML = `<span class="txt">${L('Grilles Serato trouvées : tous les morceaux peuvent recevoir leurs cues.')}</span>`;
    S.gridT = setTimeout(() => box.className = 'hidden', 15000);
    if (S.filter === 'nogrid') S.filter = 'all';
  } else box.className = 'hidden';
  S.noGridSeen = n;
}
function cueCell(r) {
  if (r.missing) return '';
  if (!r.writable) return '';
  if (r.nogrid) return `<span class="warn">${L('à analyser dans Serato')}</span>`;
  if (r.analysis === 'error') return `<span class="muted">${L('rien à écrire')}</span>`;
  if (r.analysis !== 'ok' && !r.written) return `<span class="muted">${L('après l’analyse')}</span>`;
  const m = S.starts[r.path] ? `<span style="color:#ff7a33">${L(S.starts[r.path].move ? 'START déplacé → mes. {k}' : 'START mes. {k}', {k: S.starts[r.path].k + 1})}</span>` :
    r.mode === 'sorties' ? (r.auto_start ? `${L('Sorties')} · <span style="color:#ff7a33">START ?</span>` : L('Sorties')) : r.mode === 'structure' ? L('Structure') : L('BARS sans START');
  if (S.checking?.has(r.path)) return `<span class="muted">${L('vérification en cours…')}</span>`;
  if (r.resolved) return `<span class="tag ok">${L('réglé')}</span> <span class="muted">${L('retiré de la caisse PhraseCraft')}</span>`;
  const nx = S.excl[r.path]?.size || r.refused || 0;
  const ex = nx ? ` · <span class="muted" title="${L('Cues refusés avec ×. Ils ne seront pas écrits. Clique sur + dans l’aperçu pour les remettre.')}">${L(nx > 1 ? '{n} refusés' : '{n} refusé', {n: nx})}</span>` : '';
  return (r.written ? `${m} · <span class="mag">${L('{n} écrits', {n: r.written})}</span>` : `${m} · <span class="muted">${L('à écrire')}</span>`) + ex;
}
/* the DOM is touched only where something changed: render() runs every second (progress), and rebuilding a few
   thousand rows each time would make the whole window sluggish. Same rows in the same order: only the rows whose
   HTML changed are replaced; otherwise the table is rebuilt once. */
const R = {paths: [], html: [], chips: ''};
function setHTML(el, html, key) { if (R[key] !== html) { el.innerHTML = html; R[key] = html; } }
function renderRows(vis) {
  const chk = S.checking || new Set();
  const html = vis.map(r => `<tr data-p="${esc(r.path)}" class="${S.cur === r.path ? 'sel' : ''}${r.resolved ? ' resolved' : ''}${chk.has(r.path) ? ' checking' : ''}${match(r) ? '' : ' stale'}"${match(r) ? '' : ` title="${esc(L('Ne correspond plus au filtre. Reste affiché jusqu’au prochain changement de filtre (ou reclique sur le filtre).'))}"`}>
    <td class="ck"><input type="checkbox" ${S.checked.has(r.path) ? 'checked' : ''}></td>
    <td title="${esc(r.path)}">${esc(r.title)}</td><td class="muted">${esc(r.where)}</td>
    <td class="an">${anaCell(r)}</td><td>${r.ncues ?? ''}</td><td>${cueCell(r)}</td></tr>`);
  const tb = $('#rows'), trs = tb.children;
  const same = trs.length === vis.length && R.paths.length === vis.length && vis.every((r, i) => r.path === R.paths[i]);
  if (same) { for (let i = 0; i < html.length; i++) if (html[i] !== R.html[i]) trs[i].outerHTML = html[i]; }
  else tb.innerHTML = html.join('');
  R.paths = vis.map(r => r.path); R.html = html;
}
function render() {
  setHTML($('#chips'), FILTERS.map(([k, l]) => `<button data-f="${k}" class="${S.filter === k ? 'on' : ''}">${l}</button>`).join(''), 'chips');
  const key = filterKey(); if (S.shownKey !== key) { S.shownKey = key; S.shown = new Set(); }
  const vis = visRows(); vis.forEach(r => S.shown.add(r.path));
  renderRows(vis);
  $('#kindSel').classList.toggle('on', !!S.kind);
  $('#thKind .arrow').textContent = S.sort === 1 ? '▲' : S.sort === -1 ? '▼' : '';
  $('#empty').style.display = S.rows.size ? 'none' : '';
  const n = S.rows.size, todo = [...S.rows.values()].filter(toAnalyse).length, unsup = [...S.rows.values()].filter(r => !r.missing && !r.writable).length;
  $('#count').textContent = n ? (S.q?.length || S.filter !== 'all' || S.kind ? L('{v} affichés sur {n} morceaux · {t} à analyser · {c} cochés', {v: vis.length, n, t: todo, c: S.checked.size})
    : L('{n} morceaux · {t} à analyser · {c} cochés', {n, t: todo, c: S.checked.size}))
    + (unsup ? ' · ' + L('{n} pas pris en charge', {n: unsup}) : '') : '';
  $('#ckAll').checked = vis.length > 0 && vis.every(r => S.checked.has(r.path));
  if (gridTodoN() !== S.noGridSeen) gridTodo();
  updateButtons();
}
$('#chips').onclick = e => { const f = e.target.dataset.f; if (f) { if (f === S.filter) S.refreshN = (S.refreshN || 0) + 1; S.filter = f; render(); } };   // same filter again: refresh
$('#kindSel').onchange = e => { S.kind = e.target.value || null; render(); };
$('#thKind').onclick = () => { S.sort = S.sort === 1 ? -1 : S.sort === -1 ? 0 : 1; render(); };   // ▲ sorties first, ▼ reversed, off
$('#ckAll').onchange = e => {
  for (const r of visRows()) e.target.checked ? S.checked.add(r.path) : S.checked.delete(r.path);
  render();
};
$('#rows').onclick = e => {
  const tr = e.target.closest('tr'); if (!tr) return;
  const p = tr.dataset.p;
  if (e.target.type === 'checkbox') { e.target.checked ? S.checked.add(p) : S.checked.delete(p); render(); return; }
  openPreview(p);
};
const target = () => { const c = [...S.checked].filter(p => S.rows.has(p)); return c.length ? c : [...S.rows.keys()]; };
function updateButtons() {
  const t = target().map(p => S.rows.get(p));
  const na = t.filter(toAnalyse).length, nw = t.filter(r => r.analysis === 'ok' && r.writable && !r.nogrid).length;
  const nre = S.checked.size ? t.filter(r => r.analysis === 'ok').length : 0;     // checked and already analysed
  $('#bAnalyse').textContent = na ? `${L('Analyser')} (${na})` : nre ? `${L('Réanalyser')} (${nre})` : L('Analyser'); $('#bAnalyse').disabled = !na && !nre;
  $('#bWrite').textContent = nw ? `${L('Écrire dans Serato')} (${nw})` : L('Écrire dans Serato'); $('#bWrite').disabled = !nw || S.prog.write?.running;
}

/* ---------------- analyse / write / undo ---------------- */
/* the write progress window: steps, bar, count and time left (from the current step's pace) */
const W_STEPS = {grilles: L('Grilles'), 'préparation': L('Préparation des cues'),
  'écriture': L('Écriture dans les fichiers'), caisses: L('Caisses PhraseCraft'), affichage: L('Mise à jour de la liste')};
function showWriteProgress(w, n) {
  const steps = w.steps || ['préparation', 'écriture', 'caisses'], i = Math.max(0, steps.indexOf(w.phase));
  const busy = !w.total;
  const pct = busy ? 0 : Math.min(100, 100 * w.done / w.total);
  let eta = '';
  if (!busy && w.done > 0 && w.now && w.phase_t) {
    const left = (w.now - w.phase_t) / w.done * (w.total - w.done);
    if (left > 5) eta = ' · ' + L('environ {t} restantes', {t: fmtT(left)});
  }
  $('#wdlgBody').innerHTML = `<h3>${L(n > 1 ? 'Écriture de {n} morceaux dans Serato' : 'Écriture de {n} morceau dans Serato', {n})}</h3>
    <ol class="steps">${steps.map((s, k) => `<li class="${k < i ? 'ok' : k === i ? 'on' : ''}">${k + 1}. ${W_STEPS[s] || s}</li>`).join('')}</ol>
    <div class="bar${busy ? ' busy' : ''}"><i style="width:${pct}%"></i><span>${busy ? '' : `${w.done} / ${w.total}`}</span></div>
    <p class="muted">${L('Étape {i} sur {n}', {i: i + 1, n: steps.length})}${eta}</p>
    <p class="muted">${L('Garde PhraseCraft ouvert et Serato fermé jusqu’à la fin.')}</p>`;
}

/* errors grouped by cause (most frequent first), each group folded with its tracks */
function groupErrors(errs) {
  const g = new Map();
  for (const e of errs) { const k = e.error || '?'; if (!g.has(k)) g.set(k, []); g.get(k).push(e.path.split('/').pop().replace(/\.[^.]+$/, '')); }
  return [...g.entries()].sort((a, b) => b[1].length - a[1].length).map(([why, ts]) =>
    `<details><summary><span class="n">${ts.length}</span><span>${esc(why)}</span></summary>${errHint(why)}<ul>${ts.map(t => `<li>${esc(t)}</li>`).join('')}</ul></details>`).join('');
}
/* what to do, for the usual causes */
function errHint(why) {
  const is = fr => why === L(fr) || why.startsWith(L(fr).slice(0, 25));
  const h = is('La grille Serato ne suit pas la musique. Corrige-la dans Serato, ou indique que la grille te convient.') ? L('Ils sont dans la caisse PhraseCraft « Grille à vérifier ». Après correction dans Serato, ferme Serato : PhraseCraft les revérifie et te propose de les écrire.')
    : is('Aucune sortie trouvée après le START.') ? L('Ils sont dans la caisse PhraseCraft « Sans sortie trouvée ». L’aperçu explique quoi faire.')
    : is('Pas encore analysé.') ? L('Analyse-les avec le bouton Analyser, puis écris-les.')
    : '';
  return h ? `<p class="hint">${esc(h)}</p>` : '';
}
async function reanalyse(paths) {
  const k = await dialog(`<h3>${L(paths.length > 1 ? 'Réanalyser {n} morceaux ?' : 'Réanalyser {n} morceau ?', {n: paths.length})}</h3>
    <p>${L('Environ {s} s par morceau. Les cues déjà écrits ne changent pas. L’aperçu montrera ensuite les nouvelles propositions.', {s: Math.round(S.prog.avg_s || 23)})}</p>`, [[L('Annuler')], [L('Réanalyser'), 'primary']]);
  if (k !== 1) return;
  try { S.prog = await api('/api/analyse', {paths}); render(); } catch (e) { info(esc(e.message)); }
}
$('#bReana').onclick = () => S.cur && reanalyse([S.cur]);
$('#bHist').onclick = () => S.cur && historyFlow(S.cur);
/* one track back to how it was before one of PhraseCraft's writes (only this file; others untouched) */
async function historyFlow(p) {
  const all = await api('/api/history', {path: p});
  const h = all.filter(x => !x.identical);
  const title = esc(S.rows.get(p)?.title || p.split('/').pop());
  if (!h.length) return info(`<h3>${L('Rien à annuler')}</h3><p>${L('PhraseCraft n’a encore rien écrit sur {t}.', {t: `<b>${title}</b>`})}</p>`);
  const k = await dialog(`<h3>${L('Revenir aux cues d’avant')}</h3>
    <p class="muted">${L('{t} revient à son état d’avant l’écriture choisie. Les autres morceaux ne changent pas.', {t: `<b>${title}</b>`})}</p>
    ${h.map((x, i) => `<label style="display:block;margin:8px 0;${x.restorable ? '' : 'opacity:.5'}">
      <input type="radio" name="hx" value="${i}" ${x.restorable ? '' : 'disabled'} ${i === h.findIndex(y => y.restorable) ? 'checked' : ''}>
      <b>${esc(bkName(x.name))}</b>${x.restorable ? '' : ` <span class="muted">${L('Modifié depuis. Annule d’abord l’écriture la plus récente.')}</span>`}
      <ul style="margin:4px 0 0 22px">${x.changes.slice(0, 12).map(c => `<li>${esc(c)}</li>`).join('')}${x.changes.length > 12 ? `<li class="muted">${L('… {n} autres', {n: x.changes.length - 12})}</li>` : ''}</ul></label>`).join('')}`,
    h.some(x => x.restorable) ? [[L('Fermer')], [L('Remettre comme avant'), 'magenta']] : [[L('Fermer')]]);
  if (k !== 1) return;
  const x = h[+document.querySelector('input[name=hx]:checked').value];
  try {
    const r = await api('/api/undo', {dir: x.dir, paths: [p]});
    await afterAction([p]); if (S.cur === p) openPreview(p);
    info(r.files ? `<h3>${L('Cues restaurés')}</h3><p>${L('{t} est revenu à son état d’avant ({w}).', {t: `<b>${title}</b>`, w: esc(bkName(x.name))})}</p>` : `<h3>${L('Rien n’a été restauré')}</h3><p>${L('Le fichier a été modifié depuis cette écriture.')}</p>`);
  } catch (e) { info(esc(e.message)); }
}
$('#bAnalyse').onclick = async () => {
  if (!target().some(p => toAnalyse(S.rows.get(p))))
    return reanalyse(target().filter(p => S.rows.get(p).analysis === 'ok'));
  const paths = target().filter(p => toAnalyse(S.rows.get(p)));
  const eta = paths.length * (S.prog.avg_s || 23);
  const k = await dialog(`<h3>${L(paths.length > 1 ? 'Analyser {n} morceaux ?' : 'Analyser {n} morceau ?', {n: paths.length})}</h3>
    <p>${L(S.prog.avg_from >= 3 ? 'Durée estimée : {d}, soit environ {s} s par morceau (mesuré sur tes dernières analyses).' : 'Durée estimée : {d}, soit environ {s} s par morceau.', {d: `<b>${fmtT(eta)}</b>`, s: Math.round(S.prog.avg_s || 23)})}</p>
    <p class="muted">${L('L’analyse utilise toute la puissance du Mac : évite de mixer en même temps. Tu peux l’arrêter à tout moment, les morceaux déjà analysés le restent.')}</p>`, [[L('Annuler')], [L('Lancer'), 'primary']]);
  if (k === 1) { try { S.prog = await api('/api/analyse', {paths}); render(); } catch (e) { info(esc(e.message)); } }
};
$('#bStop').onclick = async () => {
  if (await dialog(`<h3>${L('Arrêter l’analyse ?')}</h3><p>${L('Le morceau en cours sera à refaire. Les autres restent analysés.')}</p>`, [[L('Continuer')], [L('Arrêter'), 'primary']]) === 1)
    await api('/api/stop', {});
};
$('#bWrite').onclick = () => writeFlow(target());
/* what happens to the cues already on the pads: keep them (free pads only) or replace them all */
const cueModeBox = (name, cur) => `<div class="cueMode">${[[false, 'Garder mes cues', 'PhraseCraft écrit seulement sur les pads libres. Ses propres anciens cues sont mis à jour, les tiens ne bougent pas.'],
      [true, 'Tout remplacer', 'Tous les cues sont remplacés, même ceux que tu as placés. Le START et le décompte sont gardés.']].map(([v, t, m]) =>
      `<label class="opt"><input type="radio" name="${name}" value="${v ? 1 : 0}" ${!!cur === v ? 'checked' : ''}><span>${L(t)}<span class="muted">${L(m)}</span></span></label>`).join('')}</div>`;
async function writeFlow(paths) {
  const rs = paths.map(p => S.rows.get(p)).filter(r => r && r.analysis === 'ok' && r.writable && !r.nogrid);
  if (!rs.length && paths.some(p => S.rows.get(p)?.nogrid))
    return info(`<h3>${L('Pas encore analysés dans Serato')}</h3><p>${L('PhraseCraft place les cues sur la grille de Serato. Dans Serato, sélectionne la caisse, clique sur « Analyze Files », puis ferme Serato.')}</p>`);
  if (!rs.length) return info(`<h3>${L('Rien à écrire')}</h3><p>${L('Les morceaux choisis ne sont pas encore analysés, ou leur format n’est pas pris en charge.')}</p>`);
  if ($('#serato').classList.contains('open'))         // say it now, not after the whole confirmation
    return info(`<h3>${L('Serato est ouvert')}</h3><p>${L('Quitte Serato, puis relance l’écriture. Sinon, Serato effacerait les nouveaux cues en se fermant.')}</p>`);
  const nc = rs.filter(r => S.starts[r.path] && r.mode === 'structure').length;
  const nm = rs.filter(r => S.starts[r.path]?.move).length;
  const ns = rs.filter(r => r.mode === 'sorties').length, nst = rs.length - ns - nc;
  const k = await dialog(`<h3>${L(rs.length > 1 ? 'Écrire les cues de {n} morceaux dans Serato ?' : 'Écrire les cues de {n} morceau dans Serato ?', {n: rs.length})}</h3>
    <ul class="plain">${ns ? `<li>${L('{n} avec un START : les sorties après le START', {n: `<b>${ns}</b>`})}</li>` : ''}
    ${nc ? `<li>${L('{n} avec le START que tu as choisi : décompte, START et sorties', {n: `<b>${nc}</b>`})}</li>` : ''}
    ${nm ? `<li>${L('{n} dont tu as déplacé le START : tout suit le nouveau START', {n: `<b>${nm}</b>`})}</li>` : ''}
    ${nst ? `<li>${L('{n} sans START : la structure du morceau', {n: `<b>${nst}</b>`})}</li>` : ''}</ul>
    <label class="opt"><input type="checkbox" id="fixGrid"><span>${L('Recaler d’abord les grilles décalées')}
      <span class="muted">${L('Seulement quand l’analyse est sûre. Les grilles à tempo variable ne sont pas touchées.')}</span></span></label>
    ${nst && S.startAuto !== 'off' ? `<label class="opt"><input type="checkbox" id="autoSure" checked><span>${L('Poser un START quand le détecteur est sûr')}
      <span class="muted">${L('Il s’appelle « START ? » pour que tu le vérifies. Pas sur les morceaux qui ont des cues perso.')}</span></span></label>` : ''}
    <h4>${L('Cues déjà présents')}</h4>${cueModeBox('wMode', S.replaceCues)}
    <p class="muted">${L('Tu pourras annuler l’écriture.')}</p>`, [[L('Annuler')], [L('Écrire'), 'magenta']]);
  if (k !== 1) return;
  const rep = document.querySelector('input[name=wMode]:checked')?.value === '1';
  if (rep !== !!S.replaceCues) { await api('/api/settings', {replace_cues: rep}); S.replaceCues = rep; }
  const auto_sure = !!document.querySelector('#autoSure')?.checked, fix_grid = !!document.querySelector('#fixGrid')?.checked;
  const starts = Object.fromEntries(rs.filter(r => S.starts[r.path]).map(r => [r.path, S.starts[r.path]]));
  const exclude = Object.fromEntries(rs.filter(r => S.excl[r.path]?.size).map(r => [r.path, [...S.excl[r.path]]]));
  try { await api('/api/write', {paths: rs.map(r => r.path), starts, auto_sure, fix_grid, exclude}); } catch (e) { return info(esc(e.message)); }
  const wd = $('#wdlg'); wd.oncancel = e => e.preventDefault();     // Escape does not hide it: the write goes on
  wd.showModal();
  const wait = async () => {
    let p;
    try { p = await api('/api/progress'); } catch (e) { return setTimeout(wait, 1000); }
    const steps = [...(p.write.steps || ['préparation', 'écriture', 'caisses']), 'affichage'];
    if (p.write.running) { showWriteProgress({...p.write, steps}, rs.length); return setTimeout(wait, 500); }
    const res = p.write.result || {};
    if (res.error) { wd.close(); return info(esc(res.error)); }
    rs.forEach(r => { delete S.starts[r.path]; delete S.excl[r.path]; });
    showWriteProgress({steps, phase: 'affichage', done: 0, total: 0}, rs.length);   // result only once all is up to date
    try { await afterActionInner(rs.map(r => r.path)); await updateReady(); } catch (e) {}
    wd.close(); $('#global').textContent = '';
    if (res.grids) res.errors = res.errors || [];
    const bks = [res.backup, res.grid_backup].filter(Boolean);
    const pl = (n, a, b) => n > 1 ? b : a;
    const k2 = await dialog(`<h3>${res.written ? L(pl(res.written, '{n} morceau écrit', '{n} morceaux écrits'), {n: res.written}) : L('Aucun morceau modifié')}</h3>
      ${res.grids ? `<p>${L(pl(res.grids, '{n} grille recalée.', '{n} grilles recalées.'), {n: res.grids})}</p>` : ''}
      ${res.unchanged ? `<p class="muted">${L(pl(res.unchanged, '{n} morceau était déjà à jour.', '{n} morceaux étaient déjà à jour.'), {n: res.unchanged})}</p>` : ''}
      ${res.errors.length ? `<p>${L(pl(res.errors.length, '{n} morceau n’a pas été modifié :', '{n} morceaux n’ont pas été modifiés :'), {n: res.errors.length})}</p>
      ${groupErrors(res.errors)}` : ''}`,
      bks.length ? [[L('Annuler l’écriture…')], [L('OK'), 'primary']] : [[L('OK'), 'primary']]);
    if (bks.length && k2 === 0) undoWrite(bks, rs.map(r => r.path), res.written || 0);
  };
  wait();
};
/* undo the write just done (cues, and grids if they were recaled in the same go) */
async function undoWrite(dirs, paths, n0) {
  const k = await dialog(`<h3>${L('Annuler l’écriture ?')}</h3><p>${L(n0 > 1 ? (dirs.length > 1 ? 'Les {n} morceaux reviennent à leur état d’avant, cues et grilles.' : 'Les {n} morceaux reviennent à leur état d’avant.')
      : (dirs.length > 1 ? 'Le morceau revient à son état d’avant, cues et grilles.' : 'Le morceau revient à son état d’avant.'), {n: n0})}</p>
    <p class="muted">${L('Un morceau modifié depuis dans Serato n’est pas touché.')}</p>`, [[L('Garder')], [L('Annuler l’écriture'), 'magenta']]);
  if (k !== 1) return;
  let n = 0, sk = 0;
  try {
    for (const d of dirs) { const r = await api('/api/undo', {dir: d}); n = Math.max(n, r.files || 0); sk += r.skipped.length; }
    await afterAction(paths);
    info(undone(n, sk));
  } catch (e) { info(esc(e.message)); }
}
$('#bUndo').onclick = async () => {
  const b = await api('/api/backups');
  if (!b.length) return info(`<h3>${L('Rien à annuler')}</h3><p>${L('PhraseCraft n’a encore rien écrit.')}</p>`);
  const k = await dialog(`<h3>${L('Annuler une écriture')}</h3><p class="muted">${L('Les morceaux reviennent à leur état d’avant. Un morceau modifié depuis dans Serato n’est pas touché.')}</p>
    ${b.slice(0, 15).map((x, i) => `<label><input type="radio" name="bk" value="${i}" ${i ? '' : 'checked'}> ${esc(bkName(x.name))} <span class="muted">(${L(x.files > 1 ? '{n} fichiers' : '{n} fichier', {n: x.files})})</span></label>`).join('')}`,
    [[L('Fermer')], [L('Choisir les morceaux…')], [L('Tout annuler'), 'magenta']]);
  if (k < 1) return;
  const bk = b[+document.querySelector('input[name=bk]:checked').value];
  let only = null;
  if (k === 1) {                                     // pick some tracks of this write
    const fs = await api('/api/backup_files', {dir: bk.dir});
    const k3 = await dialog(`<h3>${L('Choisir les morceaux à restaurer')}</h3><p class="muted">${esc(bkName(bk.name))}</p>
      <input id="ubSearch" type="search" placeholder="${L('Rechercher…')}" style="width:100%;margin:6px 0">
      <label class="muted"><input type="checkbox" id="ubAll"> ${L('Tout cocher')}</label>
      <div id="ubList" style="max-height:50vh;overflow:auto;margin-top:6px">${fs.map(f => `<label class="ub" data-t="${esc(fold(f.title))}" style="display:block">
        <input type="checkbox" value="${esc(f.path)}" ${f.restorable ? '' : 'disabled'}> ${esc(f.title)}${f.restorable ? '' : ` <span class="muted">${L('modifié depuis')}</span>`}</label>`).join('')}</div>`,
      [[L('Fermer')], [L('Restaurer'), 'magenta']]);
    if (k3 !== 1) return;
    only = [...document.querySelectorAll('#ubList input:checked')].map(i => i.value);
    if (!only.length) return;
  }
  try {
    const r = await api('/api/undo', {dir: bk.dir, paths: only});
    await afterAction(only || [...S.rows.keys()]);
    info(undone(r.files, r.skipped.length));
  } catch (e) { info(esc(e.message)); }
};
function undone(n, sk) {
  return `<h3>${L(n > 1 ? '{n} morceaux restaurés' : n ? '1 morceau restauré' : 'Aucun morceau restauré', {n})}</h3>${sk ? `<p class="muted">${L(sk > 1 ? '{n} morceaux modifiés depuis n’ont pas été touchés.' : '1 morceau modifié depuis n’a pas été touché.', {n: sk})}</p>` : ''}`;
}
/* search + 'check all' inside the pick dialog (the dialog's HTML is rebuilt each time) */
document.addEventListener('input', e => {
  if (e.target.id === 'ubSearch') {
    const q = fold(e.target.value).split(/\s+/).filter(Boolean);
    document.querySelectorAll('#ubList .ub').forEach(l => l.style.display = q.every(w => l.dataset.t.includes(w)) ? 'block' : 'none');
  }
});
document.addEventListener('change', e => {
  if (e.target.id === 'ubAll') document.querySelectorAll('#ubList .ub').forEach(l => {
    const i = l.querySelector('input'); if (l.style.display !== 'none' && !i.disabled) i.checked = e.target.checked; });
});
/* 'cues-20261206-092624' -> 'Cues · 06/12 09:26' */
function bkName(n) {
  const m = n.match(/^([a-z-]+?)-(\d{8})-(\d{4})/);
  const kind = {cues: L('Écriture des cues'), grille: L('Recalage des grilles'), 'valider-start': L('Validation du START'), 'effacer-cues': L('Effacement des cues')}[m?.[1]] || (m?.[1] || n);
  if (!m) return n;
  const d = new Date(+m[2].slice(0, 4), +m[2].slice(4, 6) - 1, +m[2].slice(6, 8), +m[3].slice(0, 2), +m[3].slice(2));
  return `${kind}, ${d.toLocaleString(LOCALE, {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'})}`;
}
async function refresh(paths) {
  for (let i = 0; i < paths.length; i += 200) {
    const rs = await api('/api/status', {paths: paths.slice(i, i + 200)});
    for (const r of rs) S.rows.set(r.path, {...r, where: S.rows.get(r.path)?.where ?? r.where});
  }
  render(); if (S.cur && paths.includes(S.cur)) openPreview(S.cur);
}

/* ---------------- progress polling ---------------- */
/* changes made in Serato (grid redone, cues moved) being checked by the engine: PhraseCraft crates and their tracks
   greyed with a bar; at the end everything is reloaded at once, then 'n fixed' is said */
/* after a write: the 'Écrire maintenant' banner follows (fewer tracks waiting, or done) */
async function updateReady() {
  const box = $('#dzCheck'); if (!box.classList.contains('todo')) return;
  const ready = await api('/api/ready', {});
  clearTimeout(S.dzT);
  if (!ready.length) {
    box.className = 'done'; box.innerHTML = `<div class="ok">${L('Cues écrits. Plus aucun morceau en attente.')}</div>`;
    S.dzT = setTimeout(() => box.className = 'hidden', 15000);
  } else {
    const b = $('#dzWrite'); if (b) b.textContent = `${L('Écrire maintenant')} (${ready.length})`;
    S.readyNow = ready;
  }
}
async function showRefresh(f) {
  const box = $('#dzCheck');
  if (!f) return;
  if (f.running) {
    S.checking = new Set(f.paths || []);
    $('#crates').classList.add('dz-checking'); box.className = '';
    const pct = f.total ? 100 * f.done / f.total : 0;
    box.innerHTML = `${f.reason === 'règles' ? L('PhraseCraft a été mis à jour : vérification de tous les morceaux analysés (une seule fois)')
      : L('Vérification des changements faits dans Serato')}
      <b>${f.done} / ${f.total}</b><div class="bar"><i style="width:${pct}%"></i></div>`;
    return;
  }
  if (!f.at || f.at === S.refreshAt) return;              // nothing new since last time
  S.refreshAt = f.at;
  if (S.checking) {                                       // a check just ended: reload what it changed
    const paths = [...S.checking]; S.checking = null;
    try { await afterActionInner(paths.filter(q => S.rows.has(q))); } catch (e) {}
  }
  $('#crates').classList.remove('dz-checking');
  const r = f.result || {}, ready = r.ready || [];
  if (r.error) { box.className = ''; box.textContent = L('La vérification s’est arrêtée : {e}', {e: r.error}); return; }
  const lines = [];
  if (r.fixed) lines.push(`<div class="ok">${L(r.fixed > 1 ? (r.grid_fixed ? '{n} morceaux réglés, dont {g} grilles' : '{n} morceaux réglés') : (r.grid_fixed ? '{n} morceau réglé, dont {g} grille' : '{n} morceau réglé'), {n: r.fixed, g: r.grid_fixed})}</div>`);
  if (r.still) lines.push(`<div class="muted">${L('{n} encore à revoir dans les caisses PhraseCraft', {n: r.still})}</div>`);
  const CRATE = {offgrid: L('Cues à recaler'), grid: L('Grille à vérifier'), startoff: L('START hors temps'), start: L('START auto à vérifier'), noexit: L('Sans sortie trouvée'), error: L('Analyse en échec')};
  const HOW = {offgrid: L('Charge cette caisse, coche tout, puis « Écrire dans Serato ». Les cues se recalent sur la grille.')};
  for (const [k, n] of Object.entries(r.new || {})) lines.push(`<div class="next">${L(n > 1 ? '{n} nouveaux morceaux dans la caisse « {c} ».' : '{n} nouveau morceau dans la caisse « {c} ».', {n: `<b>${n}</b>`, c: CRATE[k] || k})}
      ${HOW[k] ? `<div class="muted">${HOW[k]}</div>` : ''}</div>`);
  if (ready.length) lines.push(`<div class="next"><b>${L(ready.length > 1 ? '{n} morceaux ont maintenant une bonne grille.' : '1 morceau a maintenant une bonne grille.', {n: ready.length})}</b>
      ${L('Il reste à écrire leurs cues.')}
      <div class="btns"><button class="magenta small" id="dzWrite">${L('Écrire maintenant')} (${ready.length})</button>
      <button class="ghost small" id="dzShow">${L('Voir la liste')}</button></div></div>`);
  if (!lines.length) { box.className = 'hidden'; return; }
  const next = ready.length || Object.keys(r.new || {}).length;
  box.className = next ? 'todo' : 'done'; box.innerHTML = lines.join('');
  clearTimeout(S.dzT);
  if (!next) S.dzT = setTimeout(() => box.className = 'hidden', 20000);   // a next step stays until done
  const load = async rd => {
    for (let k = 0; k < rd.length; k += 200) addRows((await api('/api/status', {paths: rd.slice(k, k + 200)})).map(x => ({...x, where: x.where || L('Prêts à écrire')})));
    S.filter = 'all'; S.q = []; $('#trackSearch').value = ''; render();
  };
  S.readyNow = ready;
  if ($('#dzWrite')) $('#dzWrite').onclick = () => busy('#dzWrite', L('Chargement…'), async () => { const rd = S.readyNow; await load(rd); writeFlow(rd); });
  if ($('#dzShow')) $('#dzShow').onclick = () => busy('#dzShow', L('Chargement…'), async () => { const rd = S.readyNow; await load(rd); rd.forEach(q => S.checked.add(q)); render();
    info(`<h3>${L(rd.length > 1 ? '{n} morceaux cochés' : '1 morceau coché', {n: rd.length})}</h3>
      <p>${L('Écoute-les dans l’aperçu si tu veux, puis clique sur « Écrire dans Serato ». Décoche ceux que tu veux laisser tels quels.')}</p>`); });
}
let askedResume = false, downCount = 0;
async function poll() {
  try {
    const before = S.prog.done || {};
    const p = await api('/api/progress'); S.prog = p;
    $('#serato').className = 'status ' + (p.serato ? 'open' : 'closed');
    $('#serato').innerHTML = p.serato ? `<i></i>${L('SERATO OUVERT')}<span>${L('écriture impossible')}</span>` : `<i></i>${L('SERATO FERMÉ')}`;
    $('#serato').title = p.serato ? L('Quitte Serato pour écrire les cues') : L('PhraseCraft peut écrire les cues');
    $('#bStop').disabled = !p.running;
    if (p.running && (p.queue.length || p.current)) {
      const n = p.queue.length + (p.current ? 1 : 0);
      $('#global').textContent = L(n > 1 ? 'Analyse : {n} morceaux restants · environ {t}' : 'Analyse : {n} morceau restant · environ {t}', {n, t: fmtT(p.eta_s)});
    } else if (!p.write.running) $('#global').textContent = '';
    if (!askedResume && p.resumable && !p.running) {
      askedResume = true;
      const k = await dialog(`<h3>${L('Reprendre l’analyse ?')}</h3><p>${L(p.resumable > 1 ? 'La dernière analyse s’est arrêtée avant la fin. {n} morceaux restent à analyser.' : 'La dernière analyse s’est arrêtée avant la fin. 1 morceau reste à analyser.', {n: p.resumable})}</p>`, [[L('Oublier')], [L('Reprendre'), 'primary']]);
      await api(k === 1 ? '/api/resume' : '/api/forget', {});
    }
    if (p.retrain?.running) $('#global').textContent = L('Le détecteur de START apprend tes derniers choix…');
    if (p.retrain?.at && p.retrain.at !== S.lastLearn) {           // a (re)training just ended: tell once
      if (S.lastLearn !== undefined && p.retrain.result) { $('#global').textContent = p.retrain.result; S.learnMsgUntil = Date.now() + 15000; }
      S.lastLearn = p.retrain.at;
    }
    if (S.learnMsgUntil && Date.now() < S.learnMsgUntil && !p.running) $('#global').textContent = p.retrain.result;
    await showRefresh(p.refresh);
    const fresh = Object.keys(p.done).filter(k => before[k] !== p.done[k] && S.rows.has(k));
    if (fresh.length) await refresh(fresh); else render();
    $('#down').classList.add('hidden'); downCount = 0;
  } catch (e) { if (++downCount >= 3) $('#down').classList.remove('hidden'); }
  setTimeout(poll, 1000);
}

/* ---------------- sample-accurate player (Web Audio; same decoding as the analysis) ---------------- */
const P = {ctx: null, buf: null, path: null, src: null, t0: 0, pos: 0, playing: false, loading: null, want: null};
function audioCtx() { return P.ctx ||= new (window.AudioContext || window.webkitAudioContext)(); }
async function loadAudio(p) {
  if (P.path === p && (P.buf || P.loading)) return P.loading;
  stopAudio(); P.path = p; P.buf = null; P.pos = 0;
  $('#pvInfo').dataset.audio = L('chargement…');
  P.loading = fetch('/api/pcm?path=' + encodeURIComponent(p)).then(r => { if (!r.ok) throw new Error('audio'); return r.arrayBuffer(); })
    .then(a => audioCtx().decodeAudioData(a)).then(b => {
      if (P.path !== p) return;
      P.buf = b; P.env = envelope(b); P.loading = null; $('#pvInfo').dataset.audio = '';
      if (S.cur === p) draw();
      $('#pvInfo').textContent = $('#pvInfo').textContent.replace(new RegExp('^' + L('chargement…') + ' · '), '');
      if (P.want != null) { const t = P.want; P.want = null; play(t); }
    }).catch(() => { if (P.path !== p) return; P.loading = null; $('#pvInfo').dataset.audio = L('audio illisible');
      if (S.cur === p) $('#pvInfo').textContent = $('#pvInfo').textContent.replace(new RegExp('^' + L('chargement…')), L('audio illisible')); });
  return P.loading;
}
function envelope(b) {                       // peak per millisecond of the decoded audio (what is played)
  const ch = [...Array(b.numberOfChannels).keys()].map(i => b.getChannelData(i)), step = Math.round(b.sampleRate / 1000);
  const n = Math.floor(b.length / step), e = new Float32Array(n); let mx = 0;
  for (let i = 0; i < n; i++) { let m = 0; for (const c of ch) for (let j = i * step, J = j + step; j < J; j++) { const a = Math.abs(c[j]); if (a > m) m = a; } e[i] = m; if (m > mx) mx = m; }
  for (let i = 0; i < n; i++) e[i] /= mx || 1;
  return {e, step, sr: b.sampleRate, ch, mx: mx || 1};
}
function stopAudio() {
  if (P.src) { P.src.onended = null; try { P.src.stop(); } catch (e) {} P.src = null; }
  if (P.playing) P.pos = curTime(); P.playing = false;
  if (P.ctx && P.ctx.state === 'running') P.ctx.suspend();      // audio device asleep when nothing plays (coreaudiod)
}
function curTime() { return P.playing ? P.ctx.currentTime - P.t0 : P.pos; }
function play(t) {
  if (!P.buf) { P.want = t; return; }                      // starts as soon as the audio is decoded
  stopAudio(); const ctx = audioCtx(); if (ctx.state === 'suspended') ctx.resume();
  t = Math.max(0, Math.min(t, P.buf.duration - 0.01));
  const s = ctx.createBufferSource(); s.buffer = P.buf; s.connect(ctx.destination);
  s.start(0, t); P.src = s; P.t0 = ctx.currentTime - t; P.playing = true; P.metroUntil = t;
  s.onended = () => { if (P.src === s) { P.playing = false; P.pos = 0; P.src = null; P.ctx.suspend(); } };
}
function togglePlay() { if (P.playing) stopAudio(); else play(P.pos); }
function beats() {                                          // every beat of the Serato grid: [time, isBarStart]
  if (S.pv?._beats) return S.pv._beats;
  const b = S.pv?.bars || [], out = [];
  for (let i = 0; i + 1 < b.length; i++) for (let j = 0; j < 4; j++) out.push([b[i][1] + (b[i + 1][1] - b[i][1]) * j / 4, j === 0]);
  return (S.pv._beats = out);
}
function click(when, accent) {
  const ctx = audioCtx(), o = ctx.createOscillator(), g = ctx.createGain();
  o.frequency.value = accent ? 1600 : 1000; g.gain.setValueAtTime(accent ? 0.5 : 0.25, when);
  g.gain.exponentialRampToValueAtTime(0.001, when + 0.04); o.connect(g); g.connect(ctx.destination); o.start(when); o.stop(when + 0.05);
}
function barAt(t) { const b = S.pv?.bars || []; let k = null; for (const [kk, tt] of b) { if (tt <= t + 0.01) k = kk; else break; } return k; }
(function tick() {                                          // playhead, current bar, metronome on the Serato grid
  if (S.pv?.duration) {
    const v = view(), now = curTime(), x = (now - v.t0) / (v.t1 - v.t0);
    $('#playhead').style.left = (x < 0 || x > 1 ? -10 : x * 100) + '%';
    const k = barAt(now); $('#playhead').dataset.bar = k != null && (P.playing || P.pos) ? L('mes. {n}', {n: k + 1}) : '';
    if (S.metro && P.playing) {
      for (const [bt, acc] of beats()) {
        if (bt <= P.metroUntil) continue; if (bt > now + 0.3) break;
        click(P.t0 + bt, acc); P.metroUntil = bt;
      }
    }
    if (S.view && P.playing && x > 0.95) {
      const w = v.t1 - v.t0, t0 = Math.min(curTime() - w * 0.1, S.pv.duration - w); S.view = {t0, t1: t0 + w}; draw();
    }
  }
  requestAnimationFrame(tick);
})();

/* ---------------- preview ---------------- */
async function openPreview(p) {
  if (S.cur !== p) { S.view = null; S.pick = false; }
  S.cur = p; render();
  $('#preview').classList.remove('hidden');
  $('#pvTitle').textContent = S.rows.get(p)?.title || p.split('/').pop(); $('#pvInfo').textContent = L('chargement…');
  loadAudio(p);
  const ch = S.starts[p], q = ch ? `&start=${ch.k}${ch.move ? '&move=1' : ''}` : '';
  let v; try { v = await api('/api/preview?path=' + encodeURIComponent(p) + q); } catch (e) { $('#pvInfo').textContent = e.message; return; }
  if (S.cur !== p) return;
  S.pv = v;
  // cues refused earlier (×): struck through, + puts them back. Matched within a beat (the grid may have moved a hair)
  const beat = v.bars?.length > 1 ? (v.bars[1][1] - v.bars[0][1]) / 4 : 0.5;
  const ref = (v.proposed || []).filter(c => (v.refused || []).some(x => Math.abs(x - c.ms) < beat * 1000)).map(c => c.ms);
  if (ref.length) S.excl[p] = new Set([...(S.excl[p] || []), ...ref]);
  $('#bReana').classList.toggle('hidden', !v.duration);
  const mode = {sorties:L('sorties après le START'), structure:L('structure'), start:L('START choisi, décompte et sorties')}[v.mode] || '';
  $('#pvInfo').textContent = [$('#pvInfo').dataset.audio, (v.bpm_grid || v.bpm) && `${v.bpm_grid || Math.round(v.bpm)} BPM`, v.duration && fmtT(v.duration), mode,
    !v.duration && ((v.checks || []).includes('error') ? L('analyse en échec') : L('pas encore analysé'))].filter(Boolean).join(' · ');
  chips(p, v);
  startRow(p, v);
  gridRow(p, v);
  guideRow(p, v);
  draw();
}
const same = (a, b) => a.name === b.name && Math.abs(a.ms - b.ms) <= 5;
// the 'existing cues' setting, switchable right in the preview: the proposal is recomputed at once
const pvMode = v => !v.duration ? '' : `<div class="pvMode"><span class="muted">${L('Cues déjà présents')}</span><span class="seg">${
  [[0, 'Garder mes cues'], [1, 'Tout remplacer']].map(([k, t]) => `<button data-mode="${k}" class="${+!!v.replace_cues === k ? 'on' : ''}">${L(t)}</button>`).join('')}</span>${
  v.pads_full ? `<span class="full">${esc(v.plan_error)} ${L('Choisis « Tout remplacer » pour voir ce que PhraseCraft écrirait.')}</span>` : ''}</div>`;
function setMode(v) {          // own line above the cues: never pushed off screen by 8 full pads
  let m = $('#pvModeRow'); if (!m) { m = document.createElement('div'); m.id = 'pvModeRow'; $('#pvCmp').before(m); }
  m.innerHTML = pvMode(v);
}
function chips(p, v) {         // current vs proposed cues, one aligned column per position in the track
  const ex = S.excl[p] || new Set(), cur = v.current || [], pro = v.proposed || [];
  const el = $('#pvCmp');
  if (!v.proposed) {             // nothing proposed (not analysed / nothing found): current cues in line + why
    const why = !v.duration ? L('pas encore analysé') : ((v.checks || []).some(c => GUIDE[c]) ? L('Rien à proposer pour l’instant. L’explication est juste en dessous.') : v.plan_error ? esc(v.plan_error) : L('Rien à proposer.'));
    el.innerHTML = `<div class="labs"><div>${L('Actuels')}</div><div>${L('Proposés')}</div></div><div class="cols">${
      cur.map(c => `<div class="col">${chip(c)}<span class="ghost"></span></div>`).join('') || '<div class="col"><span class="ghost"></span><span class="ghost"></span></div>'
    }</div>${v.pads_full ? '' : `<div class="sum muted">${why}</div>`}`;
    setMode(v);
    return;
  }
  const near = (a, b) => Math.abs(a.ms - b.ms) <= 5;
  const cols = [];
  for (const c of [...cur, ...pro]) if (!cols.some(x => Math.abs(x - c.ms) <= 5)) cols.push(c.ms);
  cols.sort((a, b) => a - b);
  let add = 0, del = 0, chg = 0;
  const cells = cols.map(ms => {
    const a = cur.find(c => Math.abs(c.ms - ms) <= 5), b = pro.find(c => Math.abs(c.ms - ms) <= 5);
    const off = b && ex.has(b.ms), kept = b && !off;
    let st = 'same';
    if (a && !kept) { st = 'del'; del++; }
    else if (!a && kept) { st = 'add'; add++; }
    else if (a && kept && (a.name !== b.name || a.color !== b.color)) { st = 'chg'; chg++; }
    return `<div class="col ${st}">${a ? chip(a, false, st === 'del') : '<span class="ghost"></span>'}${
      b ? chip(b, true, false, off) : '<span class="ghost"></span>'}</div>`;
  }).join('');
  const sum = !add && !del && !chg ? `<span class="eq">${L('déjà à jour')}</span>`
    : `<span class="dif">${[add && L(add > 1 ? '{n} nouveaux' : '{n} nouveau', {n: add}), chg && L(chg > 1 ? '{n} modifiés' : '{n} modifié', {n: chg}),
        del && L(del > 1 ? '{n} retirés' : '{n} retiré', {n: del})].filter(Boolean).join(' · ')}</span>`;
  el.innerHTML = `<div class="labs"><div>${L('Actuels')}</div><div>${L('Proposés')}</div></div><div class="cols">${cells}</div><div class="sum">${sum}</div>`;
  setMode(v);
}
function chip(c, prop, struck, off) {
  const x = prop && c.color === 'cc00cc' ? `<i class="x" data-x="${c.ms}" title="${off ? L('Remettre ce cue') : L('Ne pas écrire ce cue, ni maintenant ni plus tard')}">${off ? '+' : '×'}</i>` : '';
  return `<span class="cue${off ? ' off' : ''}${struck ? ' struck' : ''}" style="background:#${c.color}" data-ms="${c.ms}">
    <span class="nm">${esc(c.name || '—')}</span><small>${c.bar ? L('mes. {n}', {n: c.bar}) : ''}</small>${x}</span>`;
}
const GUIDE = {           // why a track is in a PhraseCraft crate, and how to put it right
  grid: [L('Grille à vérifier'), L('La grille Serato ne suit pas la musique. Les cues tomberaient au mauvais endroit, donc PhraseCraft ne les écrit pas.'),
    [['metro', L('Métronome')], ['accept', L('La grille me convient')]],
    `<ol class="steps"><li>${L('Écoute avec le métronome (touche M) pour entendre où ça décroche.')}</li>
    <li>${L('Corrige la grille dans Serato. Pour un morceau joué live, utilise Lucid.')}</li>
    <li>${L('Ferme Serato. PhraseCraft revérifie le morceau tout de suite.')}</li>
    <li>${L('Clique sur « Écrire maintenant » quand PhraseCraft te le propose.')}</li></ol>
    ${L('Si la grille te va comme elle est, clique sur « La grille me convient ».')}`],
  offgrid: [L('Cues à recaler'), L('La grille a changé depuis l’écriture et les cues PhraseCraft ne tombent plus sur les mesures. Réécris le morceau pour les recaler. Ton START et tes décomptes ne bougent pas.'),
    [['rewrite', L('Réécrire ce morceau')]]],
  startoff: [L('START hors temps'), L('Ton START tombe entre deux temps de la grille, souvent parce que la grille a été refaite. Cale-le sur la mesure : le décompte et les sorties suivent.'),
    [['snap', L('Caler sur la mesure la plus proche')], ['move', L('Déplacer…')], ['accept', L('Le laisser ainsi')]]],
  start: [L('START auto à vérifier'), L('Ce START a été posé automatiquement. Écoute-le avec Entrée, puis valide-le avec V ou déplace-le.'),
    [['listen', L('Écouter')], ['validate', L('Valider')], ['move', L('Déplacer…')]]],
  noexit: [L('Sans sortie trouvée'), L('PhraseCraft n’a trouvé aucune sortie après le START : pas de refrain, de break, d’instru ni d’outro. Le morceau est aussi trop court pour la sortie de secours {c}.', {c: CUE.outro + ' 8'}),
    [['accept', L('Pas besoin de sortie')]],
    `<ol class="steps"><li>${L('Écoute l’aperçu : les sections détectées sont en couleur sur la forme d’onde.')}</li>
    <li>${L('Si tu veux une sortie, pose-la toi-même dans Serato et donne-lui un nom. PhraseCraft la gardera.')}</li>
    <li>${L('Sinon, clique sur « Pas besoin de sortie » pour retirer le morceau de cette caisse.')}</li></ol>`],
  error: [L('Analyse en échec'), L('PhraseCraft n’a pas pu lire ce morceau. Relance l’analyse. Si ça échoue encore, le fichier est peut-être abîmé ou protégé.'),
    [['reana', L('Réanalyser')]]],
};
function guideRow(p, v) {
  const el = $('#pvGuide'), cs = (v.checks || []).filter(c => GUIDE[c]);
  if (!cs.length) { el.classList.add('hidden'); return; }
  el.classList.remove('hidden');
  // compact: title + one sentence + buttons on one line; the detailed steps folded under « Comment faire »
  el.innerHTML = cs.map(c => `<div class="gRow"><div class="gTxt"><b>${esc(GUIDE[c][0])}</b> ${GUIDE[c][1]}
      ${GUIDE[c][3] ? `<details><summary>${L('Comment faire')}</summary>${GUIDE[c][3]}</details>` : ''}</div>
    <div class="gBtns">${GUIDE[c][2].map(([a, l]) => `<button data-g="${a}" data-c="${c}">${esc(l)}</button>`).join('')}</div></div>`).join('');
  el.onclick = async e => {
    const b = e.target.closest('button'); if (!b) return;
    const a = b.dataset.g, c = b.dataset.c;
    if (a === 'metro') { $('#metro').click(); if (!P.playing) play(30); }
    else if (a === 'accept') { await api('/api/accept', {path: p, check: c}); await afterAction([p]); openPreview(p); }
    else if (a === 'rewrite') writeFlow([p]);
    else if (a === 'move') { S.pick = true; $('#tl').classList.add('pick'); startRow(p, v); }
    else if (a === 'snap' && v.own_start) { const k = v.own_start.k_near ?? (v.own_start.bar - 1); S.starts[p] = {k, move: true, ms: v.own_start.ms}; render(); openPreview(p); }
    else if (a === 'listen') { const st = (v.current || []).find(x => /^START/.test(x.name)); if (st) play(Math.max(0, st.ms / 1000 - 4)); }
    else if (a === 'validate') validateStart(p);
    else if (a === 'reana') reanalyse([p]);
  };
}
function gridRow(p, v) {
  const g = v.grid, el = $('#pvGrid');
  if (!g) { el.innerHTML = ''; return; }
  const ph = g.phase > 2 ? g.phase - 4 : g.phase, off = Math.round(Math.abs(g.beat_offset || 0) * 100);
  const shiftTxt = g.phase && off > 6 ? L('le 1 est à {b} temps du bon temps, temps décalés de {p} %', {b: Math.abs(ph), p: off})
    : g.phase ? L('le 1 est à {b} temps du bon temps', {b: Math.abs(ph)}) : off > 6 ? L('temps décalés de {p} %', {p: off}) : '';
  const txt = {
    ok: `<span class="ok">${L('bonne')}</span>`,
    shift: `<span class="warn">${L('décalée')}</span>${shiftTxt ? COLON + shiftTxt : ''}`,
    retempo: `<span class="warn">${L('BPM faux')}</span>${COLON}${L('les temps glissent, le bon tempo est {b} BPM', {b: g.bpm_fit})}`,
    check: `<span class="warn">${L('à vérifier')}</span>${COLON}${L('le 1 est peut-être décalé de 2 temps, vérifie à l’oreille')}`,
    flex: `<span class="bad">${L('à refaire')}</span>${COLON}${L('la grille Lucid ne suit pas la musique par endroits. Relance Lucid dans Serato.')}`,
    redo: `<span class="bad">${L('à refaire')}</span>${COLON}${L('le tempo varie, utilise une grille Lucid dans Serato.')}`,
    none: `<span class="bad">${L('absente')}</span>${COLON}${L('analyse le morceau dans Serato, puis recommence.')}`,
    error: `<span class="muted">${esc(g.why || '')}</span>`}[g.state] || '';
  el.innerHTML = `<span class="muted">${L('Grille :')}</span> ${txt}` + (['shift', 'retempo'].includes(g.state) ? ` <button id="bGrid">${L('Recaler la grille')}</button>` : '');
  const b = $('#bGrid'); if (!b) return;
  b.onclick = async () => {
    if ($('#serato').classList.contains('open')) return info(`<h3>${L('Serato est ouvert')}</h3><p>${L('Quitte Serato, puis recommence.')}</p>`);
    if (await dialog(`<h3>${L('Recaler la grille ?')}</h3><p><b>${esc(S.rows.get(S.cur)?.title || v.title)}</b></p><p>${g.state === 'retempo' ? L('Nouveau BPM {b} et nouveau 1.', {b: g.bpm_fit}) : L('Même BPM, grille décalée sur les bons temps.')} ${L('Les cues ne bougent pas.')}</p>
      <p class="muted">${L('Une grille Lucid est décalée en bloc et garde ses changements de tempo. Tu pourras annuler.')}</p>`, [[L('Annuler')], [L('Recaler'), 'primary']]) !== 1) return;
    try { const r = await api('/api/grid', {paths: [p]}); await afterAction([p]);
      info(r.written ? `<h3>${L('Grille recalée')}</h3><p>${L('Tu peux la contrôler dans Serato.')}</p>` : `<h3>${L('Grille non modifiée')}</h3><p>${esc(r.errors.map(e => e.error).join(', '))}</p>`);
    } catch (e) { info(esc(e.message)); }
  };
}
function ownStartRow(p, v) {      // track that already has a START: move it (on the grid) / validate 'START ?'
  const el = $('#pvStart'), o = v.own_start, ch = S.starts[p];
  el.classList.remove('hidden');
  el.innerHTML = `<span class="muted">${L('Ton START :')}</span> <b>${L('mes. {n}', {n: o.bar})}</b>` +
    (v.start_off_beat ? ` <span class="warn">${L('entre deux temps, cale-le sur la mesure')}</span>` : '') +
    (ch?.move ? (ch.k + 1 === o.bar ? ` <b style="color:#ff7a33">${L('décompte complété')}</b> <button data-undo="1">${L('Annuler')}</button>`
               : ` → <b style="color:#ff7a33">${L('mes. {n}', {n: ch.k + 1})}</b> <button data-undo="1">${L('Annuler le déplacement')}</button>`) : '') +
    ` <button data-pick="1" class="${S.pick ? 'on' : ''}" title="${L('Ou Option-clic sur la forme d’onde. Le START se cale sur la mesure.')}">${S.pick ? L('Clique sur la forme d’onde…') : L('Déplacer le START…')}</button>` +
    (() => {                         // usual countdown (16/8/4) missing although it fits before the START
      if (ch?.move) return '';
      const k = o.bar - 1, have = new Set((v.current || []).map(c => (c.name.match(/^(\d+) ?BARS?$/i) || [])[1]).filter(Boolean).map(Number));
      const want = [16, 8, 4].filter(n => n <= k), miss = want.filter(n => !have.has(n));
      return miss.length ? ` <button data-complete="${k}">${L('Compléter le décompte')} (+${miss.map(n => n + ' BARS').join(', +')})</button>` : '';
    })() +
    (/\?$/.test(o.name.trim()) ? ` <button data-validate="1" class="primary" title="${L('Touche V')}">${L('Valider ce START')}</button> <span class="muted">${L('posé automatiquement')}</span>` : '') +
    '';
  el.onclick = async e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.pick) { S.pick = !S.pick; $('#tl').classList.toggle('pick', S.pick); ownStartRow(p, v); return; }
    if (b.dataset.undo) { delete S.starts[p]; render(); openPreview(p); return; }
    if (b.dataset.complete) { S.starts[p] = {k: +b.dataset.complete, move: true, ms: o.ms}; render(); openPreview(p); return; }
    if (b.dataset.validate) validateStart(p);
  };
}
async function validateStart(p) {
  try {
    const r = await api('/api/validate', {paths: [p]});
    if (!r.written) return info(`<h3>${L('START non validé')}</h3><p>${esc((r.errors[0] || {}).error || L('Ce morceau n’a pas de START à valider.'))}</p>`);
    await afterAction([p]); openPreview(p);
  } catch (e) { info(esc(e.message)); }
}
function startRow(p, v) {
  const sp = v.start_proposal, el = $('#pvStart');
  if (v.own_start) return ownStartRow(p, v);
  if (!sp || !sp.cands.length) { el.classList.add('hidden'); return; }
  const ch = S.starts[p];
  el.classList.remove('hidden');
  el.innerHTML = `<span class="muted">${L('START proposé :')}</span>` + sp.cands.map((c, i) =>
    `<button data-k="${c.k}" data-ms="${c.ms}" data-i="${i}" class="${ch && ch.k === c.k ? 'on' : ''}">${i + 1}. ${L('mes. {n}', {n: c.bar})} · ${Math.round(c.prob * 100)} %${
      c.countdown.length ? ' · ' + c.countdown.join('/') : ''}</button>`).join('') +
    (ch && ch.manual ? `<button class="on" data-k="${ch.k}" data-ms="${ch.ms}">${L('mes. {n}', {n: ch.k + 1})} · ${L('posé à la main')}</button>` : '') +
    `<button data-pick="1" class="${S.pick ? 'on' : ''}" title="${L('Ou Option-clic sur la forme d’onde')}">${S.pick ? L('Clique sur la forme d’onde…') : L('Poser le START…')}</button>` +
    `<button data-k="" class="${ch ? '' : 'on'}">${L('Pas de START')}</button>` +
    (sp.sure ? `<span class="sure">${L('détecteur sûr')}</span>` : `<span class="muted">${L('écoute avant de choisir')}</span>`);
  el.onmouseover = e => { const b = e.target.closest('button[data-i]'); const h = b ? +b.dataset.i : null;
    if (h !== S.hoverCand) { S.hoverCand = h; draw(); } };
  el.onmouseleave = () => { if (S.hoverCand != null) { S.hoverCand = null; draw(); } };
  el.onclick = e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.pick) { S.pick = !S.pick; $('#tl').classList.toggle('pick', S.pick); startRow(p, v); return; }
    if (b.dataset.k === '') delete S.starts[p]; else { S.starts[p] = {k: +b.dataset.k, auto: false}; play(+b.dataset.ms / 1000); }
    render(); openPreview(p);
  };
}
document.addEventListener('click', async e => {
  const m = e.target.closest('.pvMode button[data-mode]');
  if (m) {                                   // same setting as ⚙︎ Settings and the write window
    const rep = m.dataset.mode === '1'; if (rep === !!S.pv?.replace_cues) return;
    await api('/api/settings', {replace_cues: rep}); S.replaceCues = rep; openPreview(S.cur);
    return;
  }
  const x = e.target.closest('.x');
  if (x) {                                   // switch a proposed cue off / on (not written)
    const p = S.cur, ex = S.excl[p] ||= new Set(), ms = +x.dataset.x, on = !ex.has(ms);
    on ? ex.add(ms) : ex.delete(ms); if (!ex.size) delete S.excl[p];
    const r = S.rows.get(p); if (r) r.refused = S.excl[p]?.size || 0;
    chips(p, S.pv); draw(); render();
    api('/api/refuse', {path: p, ms, on}).catch(err => info(esc(err.message)));   // remembered for every later write
    return;
  }
  const c = e.target.closest('.cue'); if (!c) return;
  play(+c.dataset.ms / 1000);
});
const view = () => S.view || {t0: 0, t1: S.pv?.duration || 1};
const tAt = (e, el) => { const r = el.getBoundingClientRect(), v = view(); return v.t0 + (e.clientX - r.left) / r.width * (v.t1 - v.t0); };
$('#metro').onclick = e => { e.stopPropagation(); S.metro = !S.metro; e.currentTarget.classList.toggle('on', !!S.metro); if (P.playing) P.metroUntil = curTime(); };
$('#tl').onclick = e => {
  if (!S.pv?.duration) return;
  const t = tAt(e, e.currentTarget);
  if ((S.pick || e.altKey) && S.pv.bars?.length && (S.pv.start_proposal || S.pv.own_start)) {   // START on a bar line
    const [k, tb] = S.pv.bars.reduce((a, b) => Math.abs(b[1] - t) < Math.abs(a[1] - t) ? b : a);
    S.starts[S.cur] = S.pv.own_start ? {k, move: true, ms: Math.round(tb * 1000)}
                                     : {k, auto: false, manual: true, ms: Math.round(tb * 1000)};
    S.pick = false;
    $('#tl').classList.remove('pick'); render(); openPreview(S.cur); play(tb); return;
  }
  play(t);
};
$('#tl').addEventListener('wheel', e => {          // zoom (vertical scroll / pinch) and pan (horizontal scroll)
  if (!S.pv?.duration) return; e.preventDefault();
  const v = view(), D = S.pv.duration, w = v.t1 - v.t0;
  if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
    const d = e.deltaX / e.currentTarget.clientWidth * w; let t0 = Math.min(Math.max(0, v.t0 + d), D - w);
    S.view = {t0, t1: t0 + w};
  } else {
    const bl = S.pv.bars?.length > 1 ? S.pv.bars[1][1] - S.pv.bars[0][1] : 2;     // zoom stops at ~ Serato's max
    const c = tAt(e, e.currentTarget), f = Math.exp(e.deltaY * 0.003), nw = Math.min(D, Math.max(6, 2 * bl, w * f));
    let t0 = c - (c - v.t0) * nw / w; t0 = Math.min(Math.max(0, t0), D - nw);
    S.view = nw >= D ? null : {t0, t1: t0 + nw};
  }
  draw();
}, {passive: false});
$('#tl').ondblclick = () => { S.view = null; draw(); };

/* keyboard: fast validation of a big batch */
window.onkeydown = e => {
  if (e.target.closest('input, textarea, dialog') || e.metaKey || e.ctrlKey || e.altKey) return;
  const vis = visRows().map(r => r.path), i = vis.indexOf(S.cur);
  const go = d => { const n = vis[Math.max(0, Math.min(vis.length - 1, (i < 0 ? -1 : i) + d))]; if (n) { openPreview(n);
    document.querySelector(`tr[data-p="${CSS.escape(n)}"]`)?.scrollIntoView({block: 'nearest'}); } };
  const k = e.key;
  if (k === ' ') { e.preventDefault(); togglePlay(); }
  else if (k === 'ArrowDown' || k === 'j') { e.preventDefault(); go(1); }
  else if (k === 'ArrowUp' || k === 'k') { e.preventDefault(); go(-1); }
  else if (k === 'm') { S.metro = !S.metro; $('#metro').classList.toggle('on', !!S.metro); if (P.playing) P.metroUntil = curTime(); }
  else if (k === 'Escape' && S.pick) { S.pick = false; $('#tl').classList.remove('pick'); startRow(S.cur, S.pv); }
  else if (!S.cur) return;
  else if ('123'.includes(k) && S.pv?.start_proposal) {
    const c = S.pv.start_proposal.cands[+k - 1]; if (!c) return;
    S.starts[S.cur] = {k: c.k, auto: false}; render(); openPreview(S.cur); play(c.ms / 1000);
  } else if (k === '0' || k === 's') { delete S.starts[S.cur]; render(); openPreview(S.cur); }
  else if (k === 'Enter') {
    const st = (S.pv?.proposed || S.pv?.current || []).find(c => /^START/.test(c.name)) ||
      (S.pv?.start_proposal && {ms: S.pv.start_proposal.cands[0].ms});
    if (st) play(Math.max(0, st.ms / 1000 - 4));
  } else if (k === 'v' && /\?$/.test(S.pv?.own_start?.name?.trim() || '')) { validateStart(S.cur);
  } else if (k === 'x') { S.checked.has(S.cur) ? S.checked.delete(S.cur) : S.checked.add(S.cur); render(); }
};
function draw() {
  const v = S.pv, cv = $('#cv'), dpr = devicePixelRatio || 1;
  const W = cv.clientWidth, H = cv.clientHeight; cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext('2d'); g.scale(dpr, dpr); g.clearRect(0, 0, W, H);
  g.font = '600 11px -apple-system, sans-serif'; g.textBaseline = 'middle';
  if (!v || !v.duration) { g.fillStyle = '#8b929c'; g.fillText(L('Pas encore analysé'), 10, H / 2); return; }
  const vw = view(), X = t => (t - vw.t0) / (vw.t1 - vw.t0) * W;
  const CUE = 16, STRIP = 22;                  // rows: current cues | section strip | waveform | proposed cues
  const sTop = CUE, wTop = CUE + STRIP + 2, wBot = H - CUE - 2, mid = (wTop + wBot) / 2, amp = (wBot - wTop) / 2 - 1;
  const secAt = t => (v.sections || []).find(s => t >= s.start && t < s.end);
  // section strip + tinted background
  for (const s of v.sections || []) {
    const [c, l] = SEC[s.label] || ['#555', s.label], x0 = X(s.start), w = Math.max(1, X(s.end) - x0);
    g.fillStyle = c + '1f'; g.fillRect(x0, wTop, w, wBot - wTop);
    g.fillStyle = c + '55'; g.fillRect(x0, sTop, w - 1, STRIP);
    g.fillStyle = c; g.fillRect(x0, sTop, 2, STRIP);
    g.save(); g.beginPath(); g.rect(x0, sTop, w - 2, STRIP); g.clip();
    g.fillStyle = '#fff'; g.fillText('» ' + l, x0 + 6, sTop + STRIP / 2); g.restore();
  }
  // waveform coloured by section (peak per pixel, mirrored)
  const env = P.path === S.cur && P.env;
  if (env) {                                    // exact waveform from the decoded audio (1 ms, raw samples when zoomed in)
    const msPerPx = (vw.t1 - vw.t0) * 1000 / W;
    for (let x = 0; x < W; x++) {
      const t0 = vw.t0 + x / W * (vw.t1 - vw.t0), t1 = vw.t0 + (x + 1) / W * (vw.t1 - vw.t0);
      let m = 0;
      if (msPerPx >= 1) { for (let i = Math.floor(t0 * 1000); i < Math.min(env.e.length, Math.ceil(t1 * 1000)); i++) if (env.e[i] > m) m = env.e[i]; }
      else { const s0 = Math.floor(t0 * env.sr), s1 = Math.max(s0 + 1, Math.ceil(t1 * env.sr));
        for (const c of env.ch) for (let j = s0; j < Math.min(c.length, s1); j++) { const a = Math.abs(c[j]); if (a > m) m = a; }
        m = Math.min(1, m / env.mx); }
      const sec = secAt((t0 + t1) / 2), c = sec ? (SEC[sec.label] || ['#999'])[0] : '#999';
      const h = Math.max(1, Math.pow(m, 0.8) * amp);
      g.fillStyle = c; g.fillRect(x, mid - h, 1, 2 * h);
    }
  } else if (v.peaks) {
    const pk = v.peaks, hop = v.peak_hop;
    for (let x = 0; x < W; x++) {
      const t0 = vw.t0 + x / W * (vw.t1 - vw.t0), t1 = vw.t0 + (x + 1) / W * (vw.t1 - vw.t0);
      let m = 0; for (let i = Math.floor(t0 / hop); i < Math.min(pk.length, Math.ceil(t1 / hop)); i++) m = Math.max(m, pk[i]);
      const sec = secAt((t0 + t1) / 2), c = sec ? (SEC[sec.label] || ['#999'])[0] : '#999';
      const h = Math.max(1, Math.pow(m, 0.8) * amp);
      g.fillStyle = c; g.fillRect(x, mid - h, 1, 2 * h);
    }
  } else if (v.energy) {
    v.energy.forEach((e, i) => { const sec = secAt(i * v.energy_hop); g.fillStyle = sec ? (SEC[sec.label] || ['#999'])[0] : '#999';
      g.fillRect(X(i * v.energy_hop), mid - e * amp, Math.max(1, X(v.energy_hop)), 2 * e * amp); });
  }
  // bar grid (Serato's): visible when there is room; numbers = Serato bar numbers
  if (v.bars?.length > 1) {
    const ppb = X(v.bars[1][1]) - X(v.bars[0][1]);
    if (ppb >= 5) {
      const every = ppb >= 40 ? 1 : ppb >= 10 ? 4 : 8;
      for (const [k, t] of v.bars) {
        const x = X(t); if (x < 0 || x > W) continue;
        g.fillStyle = k % 4 === 0 ? '#ffffff40' : '#ffffff18'; g.fillRect(x, wTop, 1, wBot - wTop);
        if (k % every === 0) { g.fillStyle = '#ffffffb0'; g.font = '10px -apple-system, sans-serif'; g.fillText(k + 1, x + 3, wTop + 8); }
      }
      g.font = '600 11px -apple-system, sans-serif';
    }
  }
  // cues: current (top) and proposed (bottom) flags + thin line over the waveform
  const marks = (list, y, top) => {
    let lastEnd = -1e9;
    const ex = S.excl[S.cur] || new Set();
    for (const c of list || []) {
      const x = X(c.ms / 1000); if (x < -60 || x > W) continue;
      g.save(); if (!top && ex.has(c.ms)) g.globalAlpha = .25;
      g.fillStyle = '#' + c.color;
      g.globalAlpha = .9; g.fillRect(x, top ? sTop : mid, 1.5, top ? mid - sTop : wBot - mid); g.globalAlpha = 1;
      const label = c.name || '•', w = g.measureText(label).width + 8, lx = Math.max(x, lastEnd + 2); lastEnd = lx + w;
      g.fillRect(lx, y - 7, w, 14); g.fillStyle = '#fff'; g.fillText(label, lx + 4, y); g.restore();
    }
  };
  if (v.start_proposal && !S.starts[S.cur]) {      // START candidates: line + label "n · mes. X", stacked so none hides another
    const lanes = [-1e9, -1e9, -1e9], H0 = wBot - 10;
    const cands = v.start_proposal.cands.map((c, i) => ({c, i, x: X(c.ms / 1000)})).sort((a, b) => a.x - b.x);
    for (const {c, i, x} of cands) {
      const hot = S.hoverCand === i;
      if (hot && c.countdown.length && v.bars) {      // hovered: shade its countdown (from the first BARS cue to START)
        const k0 = c.k - c.countdown[0], b0 = v.bars.find(b => b[0] === k0);
        if (b0) { g.fillStyle = '#cc440033'; g.fillRect(X(b0[1]), wTop, x - X(b0[1]), wBot - wTop); }
      }
      g.setLineDash(hot ? [] : [4, 3]); g.strokeStyle = hot ? '#ffffff' : '#ff8a4ccc'; g.lineWidth = hot ? 2 : 1.5;
      g.beginPath(); g.moveTo(x, wTop); g.lineTo(x, wBot); g.stroke(); g.setLineDash([]); g.lineWidth = 1;
      const l = `${i + 1} · ${L('mes. {n}', {n: c.bar})}`, w = g.measureText(l).width + 10;
      let lane = lanes.findIndex(e => x >= e + 3); if (lane < 0) lane = lanes.indexOf(Math.min(...lanes));
      lanes[lane] = x + w; const y = H0 - lane * 17;
      g.fillStyle = hot ? '#ffffff' : '#cc4400'; g.fillRect(x, y - 7, w, 15);
      g.fillStyle = hot ? '#cc4400' : '#fff'; g.fillText(l, x + 5, y + 1);
    }
  }
  marks(v.current, CUE / 2, true);
  marks(v.proposed, H - CUE / 2, false);
}
window.onresize = () => S.pv && draw();

/* ---------------- right-click menu on a track ---------------- */
document.addEventListener('contextmenu', e => {
  if (e.target.closest('input, textarea')) return;            // keep the system menu for text fields
  e.preventDefault(); closeMenu();
  const tr = e.target.closest('tr[data-p]'); if (!tr) return;
  const p = tr.dataset.p, r = S.rows.get(p); if (!r) return;
  const many = S.checked.has(p) && S.checked.size > 1;          // acts on the checked tracks if this one is checked
  const sel = many ? [...S.checked].filter(q => S.rows.has(q)) : [p], n = sel.length, s = n;
  const anyOk = sel.some(q => S.rows.get(q).analysis === 'ok'), anyTodo = sel.some(q => toAnalyse(S.rows.get(q)));
  const items = [
    !many && [L('Ouvrir l’aperçu'), () => openPreview(p)],
    anyTodo && [L(n > 1 ? 'Analyser {n} morceaux' : 'Analyser ce morceau', {n}), () => api('/api/analyse', {paths: sel.filter(q => toAnalyse(S.rows.get(q)))}).then(x => { S.prog = x; render(); }).catch(err => info(esc(err.message)))],
    anyOk && [L(n > 1 ? 'Réanalyser {n} morceaux' : 'Réanalyser ce morceau', {n}), () => reanalyse(sel.filter(q => S.rows.get(q).analysis === 'ok'))],
    anyOk && [L(n > 1 ? 'Écrire {n} morceaux dans Serato…' : 'Écrire ce morceau dans Serato…', {n}), () => writeFlow(sel)],
    !many && r.auto_start && [L('Valider le START ?'), () => validateStart(p)],
    !many && [L('Revenir aux cues d’avant…'), () => historyFlow(p)],
    '-',
    !many && [L('Afficher dans le Finder'), () => api('/api/reveal_track', {path: p})],
    [S.checked.has(p) ? (many ? L('Décocher {n} morceaux', {n}) : L('Décocher')) : L('Cocher'), () => { const on = S.checked.has(p); sel.forEach(q => on ? S.checked.delete(q) : S.checked.add(q)); render(); }],
    '-',
    [L(n > 1 ? 'Effacer tous les cues de {n} morceaux…' : 'Effacer tous les cues de ce morceau…', {n}), () => wipeFlow(sel), 'danger'],
  ].filter(Boolean);
  const m = document.createElement('div'); m.className = 'ctx'; m.id = 'ctx';
  m.innerHTML = items.map((it, i) => it === '-' ? '<hr>' : `<div class="it ${it[2] || ''}" data-i="${i}">${esc(it[0])}</div>`).join('');
  document.body.appendChild(m);
  m.style.left = Math.min(e.clientX, innerWidth - m.offsetWidth - 8) + 'px';
  m.style.top = Math.min(e.clientY, innerHeight - m.offsetHeight - 8) + 'px';
  m.onclick = ev => { const d = ev.target.closest('.it'); if (!d) return; closeMenu(); items[+d.dataset.i][1](); };
});
function closeMenu() { $('#ctx')?.remove(); }
document.addEventListener('mousedown', e => { if (!e.target.closest('#ctx')) closeMenu(); });
window.addEventListener('blur', closeMenu);
async function wipeFlow(paths) {
  if ($('#serato').classList.contains('open')) return info(`<h3>${L('Serato est ouvert')}</h3><p>${L('Quitte Serato, puis recommence.')}</p>`);
  const k = await dialog(`<h3>${L('Effacer tous les cues ?')}</h3>
    <p>${paths.length > 1 ? L('Les {n} morceaux perdent tous leurs hot cues, y compris le START et tes cues perso. La grille ne change pas.', {n: paths.length})
      : L('{t} perd tous ses hot cues, y compris le START et tes cues perso. La grille ne change pas.', {t: `<b>${esc(S.rows.get(paths[0]).title)}</b>`})}</p>
    <p class="muted">${L('Tu pourras annuler avec « Annuler une écriture… ».')}</p>`,
    [[L('Annuler')], [L('Effacer'), 'magenta']]);
  if (k !== 1) return;
  try { const r = await api('/api/wipe', {paths}); await afterAction(paths);
    info(`<h3>${L('Cues effacés')}</h3><p>${L(many(r.written) ? '{n} morceaux n’ont plus de cues.' : '{n} morceau n’a plus de cues.', {n: r.written})}${r.errors.length ? ' ' + L('{n} n’ont pas pu être modifiés.', {n: r.errors.length}) : ''}</p>`);
  } catch (e) { info(esc(e.message)); }
}

/* ---------------- settings / learning ---------------- */
const LANGS = [['fr', 'Français'], ['en', 'English'], ['es', 'Español']];
const CUE_LABELS = [['intro', 'Intro'], ['verse', 'Couplet'], ['chorus', 'Refrain'], ['bridge', 'Pont'], ['break', 'Break'],
  ['inst', 'Instru'], ['solo', 'Solo'], ['outro', 'Outro']];
/* cue names: a preset per language, every name can be changed (max 6 characters, kept upper case) */
function cueNamesBox(st) {
  const lang = st.cue_lang || 'fr', cur = st.cue_current || {};
  return `<div class="row"><label style="margin:0">${L('Langue des noms')} <select id="sCueLang">${LANGS.map(([k, n]) =>
      `<option value="${k}" ${k === lang ? 'selected' : ''}>${n}</option>`).join('')}</select></label></div>
    <div class="cuenames">${CUE_LABELS.map(([k, n]) => `<label><span class="muted">${L(n)}</span>
      <input type="text" data-cue="${k}" maxlength="6" value="${esc(cur[k] || '')}"></label>`).join('')}</div>
    <p class="muted" id="cueEx"></p>`;
}
function cueNamesWire(st) {
  const sel = $('#sCueLang'); if (!sel) return;
  const ex = () => { const v = k => ($(`[data-cue=${k}]`).value || '').toUpperCase().replace(/[^0-9A-ZÀ-Ý]/g, '');
    const j = (b, n) => (b + ' ' + n).length <= 6 ? b + ' ' + n : b + n;
    $('#cueEx').textContent = L('Exemple : {a}, {b}, {c}', {a: j(v('chorus'), 8), b: j(v('chorus'), 16), c: j(v('outro'), 8)}); };
  sel.onchange = () => { const p = st.cue_presets[sel.value]; document.querySelectorAll('[data-cue]').forEach(i => i.value = p[i.dataset.cue]); ex(); };
  document.querySelectorAll('[data-cue]').forEach(i => i.oninput = () => { i.value = i.value.toUpperCase(); ex(); });
  ex();
}
function cueNamesValue(st) {
  const lang = $('#sCueLang').value, p = st.cue_presets[lang], names = {};
  document.querySelectorAll('[data-cue]').forEach(i => { const v = i.value.trim().toUpperCase(); if (v && v !== p[i.dataset.cue]) names[i.dataset.cue] = v; });
  return {cue_lang: lang, cue_names: names};
}
$('#bSettings').onclick = async () => {
  const [st, cr, p, co, ver, ln, dc] = await Promise.all([api('/api/settings'), api('/api/crates'), api('/api/progress'),
    api('/api/corrections'), api('/api/version'), api('/api/learning'), api('/api/phrasecraft_crates')]);
  const roots = [...new Set(cr.filter(c => !c.smart).map(c => c.parts[0]))];
  const rt = p.retrain || {};
  const cands = [...new Set([...(st.serato_candidates || []), st.serato_found].filter(Boolean))];
  const LH = (ln.history || []).filter(x => x.exact != null && x.adopted).pop() || {};
  const on10 = v => v == null ? null : Math.round(v * 10);
  const sureTxt = on10(LH.sure) ? ', ' + L('juste {n} fois sur 10', {n: on10(LH.sure)}) : '', halfTxt = on10(LH.half) ? ', ' + L('juste {n} fois sur 10', {n: on10(LH.half)}) : '';
  const open = `<button type="button" data-reveal="{w}">${L('Ouvrir')}</button>`;
  const dlgP = dialog(`<h3>${L('Réglages')} <span class="muted" style="font-weight:400">· PhraseCraft ${esc(ver.version)}</span></h3>
    <fieldset><legend>${L('Langue')}</legend>
      <div class="row"><select id="sLang">${LANGS.map(([k, n]) => `<option value="${k}" ${k === LANG ? 'selected' : ''}>${n}</option>`).join('')}</select></div>
      <p class="muted">${L('La langue de l’app et des caisses PhraseCraft dans Serato.')}</p>
    </fieldset>
    <fieldset><legend>${L('Noms des cues')}</legend>
      <p class="muted">${L('Les noms que PhraseCraft donne aux cues dans Serato, 6 caractères au plus. START et les décomptes BARS gardent leur nom. Les cues déjà écrits avec d’autres noms restent reconnus.')}</p>
      ${cueNamesBox(st)}
    </fieldset>
    <fieldset><legend>${L('Ta bibliothèque Serato')}</legend>
      <p class="muted">${L('Le dossier _Serato_ où se trouvent tes caisses.')}</p>
      <div class="row"><select id="sSerato">${cands.map(c => `<option ${c === st.serato_found ? 'selected' : ''}>${esc(c)}</option>`).join('')}</select>
        ${open.replace('{w}', 'serato')} <button type="button" id="sPickSerato">${L('Choisir…')}</button></div>
      ${ver.serato_ok ? '' : `<p class="bad">${L('Aucune bibliothèque Serato trouvée. Installe Serato DJ Pro et ouvre-le une fois, ou choisis le dossier _Serato_ s’il est ailleurs.')}</p>`}
    </fieldset>
    <fieldset><legend>${L('Morceaux à analyser')}</legend>
      <p class="muted">${L('Le bouton « Non analysés » cherche dans ces caisses. Si aucune n’est cochée, il cherche partout.')}</p>
      ${roots.map(r => `<label><input type="checkbox" name="root" value="${esc(r)}" ${st.new_roots.some(x => r.startsWith(x)) ? 'checked' : ''}> ${esc(r)}</label>`).join('')}
    </fieldset>
    <fieldset><legend>${L('Cues de sortie')}</legend>
      <p class="muted">${L('Les endroits où enchaîner le morceau suivant : refrain, break, instru, pont, solo ou outro. Jamais sur un couplet.')}</p>
      <label>${L('Pas de sortie avant {n} mesures après le START', {n: `<input type="number" id="sMin" min="4" max="64" step="4" value="${st.exit_min_bars}" style="width:60px">`})}</label>
      <label>${L('ni après {n} minutes', {n: `<input type="number" id="sMax" min="1" max="10" step="0.5" value="${st.exit_max_min}" style="width:60px">`})}</label>
    </fieldset>
    <fieldset><legend>${L('Cues déjà présents')}</legend>
      <p class="muted">${L('Ce que fait l’écriture avec les cues qui sont déjà sur les pads. Tu peux aussi le choisir à chaque écriture.')}</p>
      ${cueModeBox('sMode', st.replace_cues)}
    </fieldset>
    <fieldset><legend>${L('Décompte avant le START')}</legend>
      <label><input type="checkbox" id="sComplete" ${st.complete_countdown ? 'checked' : ''}> ${L('Ajouter les décomptes qui manquent')}</label>
      <p class="muted">${L('Pour les morceaux qui ont déjà un START, PhraseCraft ajoute les décomptes 16, 8 ou 4 BARS qui manquent s’ils ont la place.')}</p>
    </fieldset>
    <fieldset><legend>${L('Pose automatique du START')}</legend>
      <p class="muted">${L('Sur les morceaux sans START, PhraseCraft peut en poser un quand il est sûr. Il s’appelle « START ? » : écoute-le, puis valide-le avec V ou déplace-le.')}</p>
      <label><input type="radio" name="sAuto" value="prudent" ${!['normal', 'off'].includes(st.start_auto) ? 'checked' : ''}> ${L('Seulement quand il est très sûr')}
        <span class="muted">${L('environ 1 morceau sur 4')}${sureTxt}</span></label>
      <label><input type="radio" name="sAuto" value="normal" ${st.start_auto === 'normal' ? 'checked' : ''}> ${L('Plus souvent')}
        <span class="muted">${L('environ 1 morceau sur 2')}${halfTxt}</span></label>
      <label><input type="radio" name="sAuto" value="off" ${st.start_auto === 'off' ? 'checked' : ''}> ${L('Jamais, je choisis le START moi-même')}</label>
    </fieldset>
    <fieldset><legend>${L('Caisses « PhraseCraft » dans Serato')}</legend>
      <p class="muted">${L('Une caisse « PhraseCraft » dans Serato regroupe les morceaux à vérifier. Elle se vide au fur et à mesure. Mise à jour quand Serato est fermé.')}</p>
      <label><input type="checkbox" id="sCrates" ${dc.on ? 'checked' : ''}> ${L('Tenir ces caisses à jour')}</label>
      ${Object.entries(dc.counts).map(([n, c]) => `<div class="row"><span>${esc(n)}</span><span class="muted">${L(many(c) ? '{n} morceaux' : '{n} morceau', {n: c})}</span></div>`).join('')}
      <div class="row">${dc.pending ? `<span class="muted">${L('En attente de la fermeture de Serato')}</span>` : ''}
        <button type="button" id="cratesNow">${L('Recalculer maintenant')}</button></div>
    </fieldset>
    <fieldset><legend>${L('Ce que PhraseCraft a appris de toi')}</legend>${learningPanel(ln, rt, co)}</fieldset>
    <fieldset><legend>${L('Dossiers et stockage')}</legend>
      <div class="row">${L('Analyses, réglages')} <code>${esc(ver.data_dir)}</code> ${open.replace('{w}', 'data')}</div>
      <div class="row">${L('Sauvegardes')} ${open.replace('{w}', 'backups')}</div>
      <div class="row">${L('Journaux techniques')} ${open.replace('{w}', 'logs')}</div>
      <div class="muted">${L('Espace libre : {n} Go', {n: ver.free_gb})}</div>
    </fieldset>`, [[L('Fermer')], [L('Enregistrer'), 'primary']]);
  cueNamesWire(st);
  $('#sPickSerato').onclick = async () => {        // saved right away: the crate list follows at once
    const r = await api('/api/pick_serato', {});
    if (r.cancelled) return;
    const fs = $('#sSerato').closest('fieldset'); fs.querySelector('p.bad')?.remove();
    if (r.error) return fs.insertAdjacentHTML('beforeend', `<p class="bad">${esc(r.error)}</p>`);
    const sel = $('#sSerato'); if (![...sel.options].some(o => o.value === r.picked)) sel.add(new Option(r.picked, r.picked));
    sel.value = r.picked; loadCrates().catch(() => {});
  };
  const k = await dlgP;
  if (k !== 1) return;
  const sel = $('#sSerato')?.value;
  if (sel && sel !== st.serato_found) { await api('/api/settings', {serato_dir: sel}); loadCrates(); }
  const lang = $('#sLang').value;
  await api('/api/settings', {new_roots: [...document.querySelectorAll('input[name=root]:checked')].map(i => i.value),
    exit_min_bars: +$('#sMin').value, exit_max_min: +$('#sMax').value, complete_countdown: $('#sComplete').checked,
    replace_cues: document.querySelector('input[name=sMode]:checked')?.value === '1',
    serato_crates: $('#sCrates').checked, ...cueNamesValue(st), ...(lang !== LANG ? {lang} : {}),
    start_auto: document.querySelector('input[name=sAuto]:checked').value});
  S.startAuto = document.querySelector('input[name=sAuto]:checked').value;
  S.replaceCues = document.querySelector('input[name=sMode]:checked')?.value === '1';
  if (lang !== LANG) location.reload();            // every text is drawn again in the new language
};
function learningPanel(ln, rt, co) {        // what the START detector learnt, in plain words (new users first)
  const h = (ln.history || []).filter(x => x.exact != null && x.adopted), last = h[h.length - 1];
  const on10 = v => v == null ? '—' : Math.round(v * 10);
  const spark = h.length > 1 ? (() => {       // accuracy over the trainings (small line, no chart library)
    const W = 120, Hh = 22, v = h.map(x => x.exact), lo = Math.min(...v) - .02, hi = Math.max(...v) + .02;
    const pts = v.map((y, i) => `${(i / (v.length - 1) * W).toFixed(1)},${(Hh - (y - lo) / (hi - lo) * Hh).toFixed(1)}`).join(' ');
    return ` <span class="muted">· ${L('évolution')}</span> <svg width="${W}" height="${Hh}" style="vertical-align:middle"><polyline points="${pts}" fill="none" stroke="#3ecf8e" stroke-width="2"/></svg>`;
  })() : '';
  const own = last?.n_user || 0, date = last?.date ? new Date(last.date.replace(' ', 'T')).toLocaleString(LOCALE, {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'}) : null;
  const corr = co.removed + co.added;
  return `<p class="muted">${L('Chaque START que tu choisis ou valides apprend tes habitudes au détecteur. Il réapprend seul toutes les {n} validations et ne garde le résultat que s’il est meilleur.', {n: ln.every})}</p>
    ${last ? `<p>${L('Aujourd’hui, le START proposé en premier est le bon {a} fois sur 10 ({b} fois sur 10 à 4 mesures près). Quand il est sûr : {c} fois sur 10.',
        {a: `<b>${on10(last.exact)}</b>`, b: on10(last.within4), c: `<b>${on10(last.sure)}</b>`})}${spark}<br>
      <span class="muted">${own >= 25 ? L('Appris sur {n} de tes START', {n: own}) : L('Pour l’instant, il s’appuie surtout sur des exemples fournis avec l’app')}${date ? ' · ' + L('mis à jour le {d}', {d: date}) : ''}</span></p>`
      : `<p>${L('Il commencera à apprendre dès tes premières validations.')}</p>`}
    <div class="lprog"><span>${L('Prochain apprentissage')}</span><i><b style="width:${Math.min(100, ln.since_last / ln.every * 100)}%"></b></i>
      <span class="muted">${L('{a} / {b} START validés', {a: ln.since_last, b: ln.every})}</span></div>
    ${ln.pending ? `<p>${L(ln.pending > 1 ? '{n} START posés automatiquement sont à vérifier.' : '1 START posé automatiquement est à vérifier.', {n: ln.pending})}
      <button type="button" id="goPending">${L('Les voir')}</button></p>` : ''}
    ${rt.running ? `<p class="muted">${L('Apprentissage en cours…')}</p>` : rt.result ? `<p class="muted">${esc(rt.result)}</p>` : ''}
    <div class="row"><button type="button" id="retrainNow" ${rt.running ? 'disabled' : ''}>${L('Réapprendre maintenant')}</button>
      ${ln.has_prev ? `<button type="button" id="revertModel" title="${L('Si les propositions te semblent moins bonnes depuis')}">${L('Annuler le dernier apprentissage')}</button>` : ''}</div>
    ${corr ? `<p class="muted" style="margin-top:8px">${L(corr > 1 ? 'Tu as corrigé {n} sorties dans Serato. À partir de 50, PhraseCraft apprendra tes préférences ({m} / 50).' : 'Tu as corrigé 1 sortie dans Serato. À partir de 50, PhraseCraft apprendra tes préférences ({m} / 50).', {n: corr, m: Math.min(corr, 50)})}</p>` : ''}`;
}
document.addEventListener('click', async e => {
  if (e.target.id === 'retrainNow') { e.preventDefault(); e.target.disabled = true; e.target.textContent = L('En cours…');
    try { await api('/api/retrain', {}); } catch (err) { info(esc(err.message)); } }
  if (e.target.id === 'cratesNow') { e.preventDefault(); e.target.disabled = true; e.target.textContent = L('Calcul…');
    try { const r = await api('/api/phrasecraft_crates', {rebuild: true}); e.target.textContent = r.pending ? L('Fait, appliqué à la fermeture de Serato') : L('Fait'); loadCrates(); }
    catch (err) { info(esc(err.message)); } }
  if (e.target.id === 'revertModel') { e.preventDefault(); const r = await api('/api/revert_model', {}); e.target.textContent = r.result || L('Fait'); }
  if (e.target.id === 'goPending') { e.preventDefault(); $('#dlg').close(); S.filter = 'start'; render();
    if (!S.rows.size) info(`<h3>${L('Liste vide')}</h3><p>${L('Charge d’abord une caisse, puis choisis le filtre « START à valider ».')}</p>`); }
});

document.addEventListener('click', e => {              // "Ouvrir" a folder in the Finder (settings)
  const b = e.target.closest('[data-reveal]'); if (b) { e.preventDefault(); api('/api/reveal', {what: b.dataset.reveal}); }
});
/* ---------------- start guide: first launch after install only (Précédent / Suivant) ---------------- */
const GUIDE_KEY = 'phrasecraftGuide';
const cueJoin = (b, n) => (b + ' ' + n).length <= 6 ? b + ' ' + n : b + n;
const GA = {      // drawings of the guide (SVG, translated, nothing from the user's library)
  wave(nm) {
    const secs = [['intro', 0, 110, .35], ['verse', 110, 210, .55], ['chorus', 210, 300, .9], ['break', 300, 350, .3],
      ['chorus', 350, 450, .9], ['outro', 450, 560, .45]];
    let bars = '';
    for (let x = 2; x < 560; x += 4) {
      const a = secs.find(s => x >= s[1] && x < s[2])[3], h = Math.max(2, a * 26 * (.6 + .4 * Math.abs(Math.sin(x * 12.9898) * 43758.5453 % 1)));
      bars += `<rect x="${x}" y="${66 - h}" width="2.4" height="${2 * h}" rx="1" fill="#5b6470"/>`;
    }
    const band = secs.map(([k, a, b]) => `<rect x="${a + 1}" y="100" width="${b - a - 2}" height="16" rx="3" fill="#ffffff0d"/>
      <text x="${(a + b) / 2}" y="111.5" text-anchor="middle" class="ga-s">${esc(nm[k])}</text>`).join('');
    const F = [[10, 0, '16 BARS', '#cccc00'], [50, 1, '8 BARS', '#00cc00'], [80, 0, '4 BARS', '#0088cc'], [110, 1, 'START', '#cc0000'],
      [210, 0, cueJoin(nm.chorus, 8), '#cc00cc'], [300, 1, cueJoin(nm.break, 16), '#cc00cc'],
      [350, 0, cueJoin(nm.chorus, 8), '#cc00cc'], [450, 1, cueJoin(nm.outro, 8), '#cc00cc']];
    const lines = F.map(([x, row, , col]) => `<line x1="${x}" y1="${row ? 20 : 4}" x2="${x}" y2="96" stroke="${col}" stroke-width="1.5"/>`).join('');
    const flags = F.map(([x, row, txt, col]) => `<rect x="${x}" y="${row ? 20 : 4}" width="${txt.length * 6.2 + 10}" height="14" rx="2" fill="${col}"/>
      <text x="${x + 5}" y="${row ? 30.5 : 14.5}" class="ga-f">${esc(txt)}</text>`).join('');     // flags over the lines
    return `<svg viewBox="0 0 560 120" class="ga">${bars}${band}${lines}${flags}</svg>`;
  },
  pads(nm) {
    const p = [['16 BARS', '#cccc00'], ['8 BARS', '#00cc00'], ['4 BARS', '#0088cc'], ['START', '#cc0000'],
      [cueJoin(nm.chorus, 8), '#cc00cc'], [cueJoin(nm.break, 16), '#cc00cc'], [cueJoin(nm.inst, 8), '#cc00cc'], [cueJoin(nm.outro, 8), '#cc00cc']];
    return `<svg viewBox="0 0 560 92" class="ga">${p.map(([t, c], i) => { const x = (i % 4) * 140, y = i < 4 ? 0 : 48;
      return `<rect x="${x + 1}" y="${y + 1}" width="132" height="40" rx="5" fill="#1b1d21" stroke="${c}" stroke-width="1.5"/>
        <rect x="${x + 1}" y="${y + 1}" width="6" height="40" rx="2" fill="${c}"/>
        <text x="${x + 16}" y="${y + 15}" class="ga-s">${i + 1}</text><text x="${x + 16}" y="${y + 32}" class="ga-p">${esc(t)}</text>`; }).join('')}</svg>`;
  },
  timeline(minBars, maxMin) {
    const total = maxMin * 30 + 24, ppb = 470 / total, x0 = 40, xa = x0 + minBars * ppb, xb = x0 + maxMin * 30 * ppb;
    let ticks = '';
    for (let b = Math.ceil(minBars / 16) * 16; b <= maxMin * 30; b += 32) ticks += `<rect x="${x0 + b * ppb - 1}" y="30" width="3" height="22" rx="1" fill="#cc00cc"/>`;
    return `<svg viewBox="0 0 560 92" class="ga"><defs><pattern id="gaH" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="2" height="6" fill="#ffffff22"/></pattern></defs>
      <rect x="10" y="34" width="540" height="14" rx="3" fill="#ffffff10"/>
      <rect x="${x0}" y="34" width="${xa - x0}" height="14" fill="url(#gaH)"/>
      <rect x="${xa}" y="34" width="${xb - xa}" height="14" fill="#cc00cc33"/>${ticks}
      <line x1="${x0}" y1="14" x2="${x0}" y2="60" stroke="#cc0000" stroke-width="2"/><text x="${x0}" y="10" text-anchor="middle" class="ga-s">START</text>
      <text x="${(x0 + xa) / 2}" y="72" text-anchor="middle" class="ga-s">${esc(L('{n} mesures', {n: minBars}))}</text>
      <text x="${(xa + xb) / 2}" y="72" text-anchor="middle" class="ga-m">${esc(L('sorties possibles'))}</text>
      <line x1="${xb}" y1="24" x2="${xb}" y2="58" stroke="#8b929c" stroke-dasharray="3 3"/>
      <text x="${xb}" y="88" text-anchor="middle" class="ga-s">${esc(L('{n} min', {n: String(maxMin).replace('.', LANG === 'en' ? '.' : ',')}))}</text></svg>`;
  },
  formats() {
    const ok = ['MP3', 'FLAC', 'WAV', 'AIFF'], no = ['M4A', 'OGG'];
    let x = 0, out = '';
    for (const f of [...ok, ...no]) { const good = ok.includes(f), w = f.length * 9 + 34;
      out += `<rect x="${x + 1}" y="4" width="${w}" height="26" rx="13" fill="${good ? '#3ecf8e1a' : 'none'}" stroke="${good ? '#3ecf8e' : '#5b6470'}"/>
        <text x="${x + 14}" y="21.5" class="${good ? 'ga-p' : 'ga-s'}">${good ? '✓' : '✕'} ${f}</text>`; x += w + 10; }
    return `<svg viewBox="0 0 560 34" class="ga">${out}</svg>`;
  },
  steps() {
    const panel = (i, body) => `<g transform="translate(${i * 190},0)"><rect x="1" y="1" width="176" height="104" rx="8" fill="#1b1d21" stroke="#33383f"/>
      <circle cx="18" cy="18" r="10" fill="#33383f"/><text x="18" y="22" text-anchor="middle" class="ga-p">${i + 1}</text>${body}</g>`;
    const box = (y, on, w) => `<rect x="14" y="${y}" width="10" height="10" rx="2" fill="${on ? '#3fa7ff' : 'none'}" stroke="${on ? '#3fa7ff' : '#5b6470'}"/><rect x="30" y="${y + 3}" width="${w}" height="4" rx="2" fill="#5b6470"/>`;
    return `<svg viewBox="0 0 560 106" class="ga">
      ${panel(0, box(36, 0, 90) + box(52, 1, 70) + box(68, 0, 100) + `<rect x="14" y="84" width="150" height="14" rx="4" fill="#3fa7ff"/><text x="89" y="94.5" text-anchor="middle" class="ga-b">${esc(L('Charger'))}</text>`)}
      ${panel(1, `<text x="36" y="22" class="ga-s">${esc(L('Analyse…'))}</text>${[40, 56, 72].map((y, k) => `<rect x="14" y="${y}" width="150" height="6" rx="3" fill="#ffffff14"/><rect x="14" y="${y}" width="${[150, 150, 70][k]}" height="6" rx="3" fill="${k < 2 ? '#3ecf8e' : '#cc00cc'}"/>`).join('')}<text x="14" y="96" class="ga-s">~30 s</text>`)}
      ${panel(2, `<rect x="14" y="40" width="150" height="20" rx="4" fill="#cc00cc"/><text x="89" y="53.5" text-anchor="middle" class="ga-b">${esc(L('Écrire dans Serato'))}</text>
        <rect x="14" y="68" width="150" height="18" rx="4" fill="none" stroke="#5b6470"/><text x="89" y="80.5" text-anchor="middle" class="ga-s">${esc(L('Annuler une écriture…'))}</text>`)}</svg>`;
  },
};

async function guide(v, st) {
  let g = null; try { g = JSON.parse(sessionStorage.getItem(GUIDE_KEY)); } catch (e) {}
  const relang = async lang => {        // the whole app changes language: save, reload, come back to the guide
    const follow = !Object.keys(g.cue.cue_names).length ? (g.cue.cue_lang = lang, {cue_lang: lang}) : {};
    sessionStorage.setItem(GUIDE_KEY, JSON.stringify(g));
    await api('/api/settings', {lang, ...follow, guide_pending: true}).catch(() => {});
    location.reload(); return new Promise(() => {});
  };
  if (!g) {
    g = {step: 0, exit_min_bars: st.exit_min_bars, exit_max_min: st.exit_max_min, start_auto: st.start_auto || 'prudent',
         cue: {cue_lang: st.cue_lang || LANG, cue_names: st.cue_names || {}}};
    const sys = (navigator.language || '').slice(0, 2);                                   // first guess: the Mac's language
    const want = LANGS.some(([k]) => k === sys) ? sys : 'en';                              // other languages: English
    if (want !== LANG) return relang(want);
  }
  const N = 6, d = $('#dlg'), form = d.querySelector('form');
  const stc = () => ({...st, cue_lang: g.cue.cue_lang, cue_current: {...st.cue_presets[g.cue.cue_lang], ...g.cue.cue_names}});
  const names = () => { if (!$('#sCueLang')) return stc().cue_current; const o = {};
    document.querySelectorAll('[data-cue]').forEach(i => o[i.dataset.cue] = i.value.trim().toUpperCase().replace(/[^0-9A-ZÀ-Ý]/g, '') || '?'); return o; };
  const keep = () => {                   // what the current screen says -> g
    if ($('#sCueLang')) g.cue = cueNamesValue(st);
    if ($('#gMin')) { g.exit_min_bars = Math.min(64, Math.max(4, +$('#gMin').value || 16)); g.exit_max_min = Math.min(10, Math.max(1, +$('#gMax').value || 5));
      g.start_auto = d.querySelector('input[name=gAuto]:checked').value; }
    sessionStorage.setItem(GUIDE_KEY, JSON.stringify(g));
  };
  const lib = v.serato_ok ? L('Bibliothèque Serato : {d}', {d: esc(v.serato)})
    : `<b class="bad">${L('Bibliothèque Serato introuvable.')}</b> ${L('Installe Serato DJ Pro et ouvre-le une fois. Si ta bibliothèque est ailleurs (disque externe, dossier déplacé), choisis son dossier _Serato_ dans ⚙︎ Réglages.')}`;
  const screens = [
    () => `<div class="g-logo"><img src="/ui/brand/mark.svg" alt=""><span class="word">Phrase<b>Craft</b></span></div>
      <h3>${L('Bienvenue dans PhraseCraft')}</h3>
      <p>${L('Ce guide prend une minute : la langue, les noms de tes cues et trois réglages. Tout reste modifiable ensuite dans ⚙︎ Réglages.')}</p>
      <label class="g-field">${L('Langue de l’app')} <select id="gLang">${LANGS.map(([k, n]) => `<option value="${k}" ${k === LANG ? 'selected' : ''}>${n}</option>`).join('')}</select></label>`,
    () => `<h3>${L('Ce que fait PhraseCraft')}</h3>${GA.wave(names())}
      <p>${L('PhraseCraft écoute chaque morceau, repère sa structure (intro, couplets, refrains, breaks…) et écrit des cues dans Serato :')}</p>
      <ul class="g-list"><li>${L('<b>START</b> et décompte <b>16 / 8 / 4 BARS</b> : où lancer le morceau.')}</li>
        <li>${L('<b class="mag">Sorties</b> : les bons endroits pour enchaîner le morceau suivant. Jamais sur un couplet.')}</li>
        <li>${L('Sans START, la structure complète du morceau.')}</li></ul>`,
    () => `<h3>${L('Avant de commencer')}</h3>${GA.formats()}
      <ul class="g-list"><li>${L('<b>Formats</b> : MP3, FLAC, WAV et AIFF. Les autres (M4A…) restent tels quels.')}</li>
        <li>${L('<b>Serato fermé</b> pour écrire. PhraseCraft travaille sur les caisses de ta bibliothèque Serato.')}</li>
        <li>${L('<b>Environ 30 secondes</b> d’analyse par morceau, Mac très sollicité : pas pendant un mix.')}</li>
        <li>${L('<b>Rien ne quitte ton Mac.</b> Chaque écriture est sauvegardée et peut être annulée.')}</li></ul>
      <p class="muted">${lib}</p>`,
    () => `<h3>${L('Noms des cues')}</h3><div id="gPads">${GA.pads(names())}</div>
      <p>${L('Les noms que PhraseCraft écrit sur les pads. Choisis une langue ou tape tes propres noms (6 caractères au plus).')}</p>${cueNamesBox(stc())}`,
    () => `<h3>${L('Trois réglages de base')}</h3><div id="gTl">${GA.timeline(g.exit_min_bars, g.exit_max_min)}</div>
      <p class="muted">${L('Les endroits où enchaîner le morceau suivant : refrain, break, instru, pont, solo ou outro. Jamais sur un couplet.')}</p>
      <label class="g-field">${L('Pas de sortie avant {n} mesures après le START', {n: `<input type="number" id="gMin" min="4" max="64" step="4" value="${g.exit_min_bars}">`})}</label>
      <label class="g-field">${L('ni après {n} minutes', {n: `<input type="number" id="gMax" min="1" max="10" step="0.5" value="${g.exit_max_min}">`})}</label>
      <p class="muted" style="margin-top:12px">${L('Sur les morceaux sans START, PhraseCraft peut en poser un quand il est sûr. Il s’appelle « START ? » : écoute-le, puis valide-le avec V ou déplace-le.')}</p>
      ${[['prudent', 'Seulement quand il est très sûr', 'environ 1 morceau sur 4'], ['normal', 'Plus souvent', 'environ 1 morceau sur 2'], ['off', 'Jamais, je choisis le START moi-même', '']].map(([k, t, m]) =>
        `<label class="g-radio"><input type="radio" name="gAuto" value="${k}" ${g.start_auto === k ? 'checked' : ''}> ${L(t)}${m ? ` <span class="muted">${L(m)}</span>` : ''}</label>`).join('')}`,
    () => `<h3>${L('Comment ça marche')}</h3>${GA.steps()}
      <ol class="steps"><li>${L('Coche une caisse à gauche et charge-la.')}</li>
        <li>${L('Analyse les morceaux, environ 30 secondes chacun.')}</li>
        <li>${L('Vérifie l’aperçu, puis écris les cues. Serato doit être fermé.')}</li></ol>
      <p class="muted">${L('Une erreur ? « Annuler une écriture… » remet tes fichiers exactement comme avant.')}</p>`,
  ];
  return new Promise(done => {
    const finish = async () => {
      keep(); d.close(); d.classList.remove('gdlg'); form.onsubmit = null; d.oncancel = null;
      await api('/api/settings', {...g.cue, exit_min_bars: g.exit_min_bars, exit_max_min: g.exit_max_min, start_auto: g.start_auto, guide_pending: false}).catch(() => {});
      await api('/api/welcomed', {}).catch(() => {});
      sessionStorage.removeItem(GUIDE_KEY); S.startAuto = g.start_auto;
      const cur = stc().cue_current;
      if (Object.keys(cur).some(k => cur[k] !== CUE[k])) location.reload(); else done();   // the UI shows the cue names
    };
    const show = () => {
      const k = g.step;
      $('#dlgBody').innerHTML = `<div class="g-screen">${screens[k]()}</div>`;
      $('#dlgMenu').innerHTML = `<span class="g-dots">${[...Array(N)].map((_, i) => `<i class="${i === k ? 'on' : i < k ? 'ok' : ''}"></i>`).join('')}</span>
        ${k < N - 1 ? `<button type="button" id="gSkip" class="link">${L('Passer')}</button>` : ''}<span class="g-sp"></span>
        ${k ? `<button type="button" id="gPrev">${L('Précédent')}</button>` : ''}
        <button type="button" id="gNext" class="primary">${k < N - 1 ? L('Suivant') : L('C’est parti')}</button>`;
      $('#gNext').onclick = () => { keep(); if (g.step < N - 1) { g.step++; show(); } else finish(); };
      if ($('#gPrev')) $('#gPrev').onclick = () => { keep(); g.step--; show(); };
      if ($('#gSkip')) $('#gSkip').onclick = finish;
      if ($('#gLang')) $('#gLang').onchange = e => relang(e.target.value);
      if ($('#sCueLang')) { cueNamesWire(stc()); const r = () => { $('#gPads').innerHTML = GA.pads(names()); };
        $('#sCueLang').addEventListener('change', r); document.querySelectorAll('[data-cue]').forEach(i => i.addEventListener('input', r)); }
      if ($('#gMin')) { const r = () => { const a = Math.min(64, Math.max(4, +$('#gMin').value || 16)), b = Math.min(10, Math.max(1, +$('#gMax').value || 5));
          $('#gTl').innerHTML = GA.timeline(a, b); };
        $('#gMin').oninput = r; $('#gMax').oninput = r; }
      $('#gNext').focus();
    };
    d.classList.add('gdlg'); d.onclose = null; form.onsubmit = e => e.preventDefault();
    d.oncancel = e => e.preventDefault();          // Échap ne ferme pas le guide : « Passer » est là pour ça
    show(); if (!d.open) d.showModal();
  });
}

async function welcome() {
  const v = await api('/api/version'); $('#ver').textContent = v.version;
  const st = await api('/api/settings').catch(() => ({}));
  S.startAuto = st.start_auto; S.replaceCues = !!st.replace_cues;
  if (!v.first_run) return;
  await guide(v, st);
}

window.addEventListener('focus', () => {          // back from Serato: re-read what may have changed there
  if (S.rows.size) afterAction([...S.rows.keys()]).catch(() => {}); else loadCrates().catch(() => {});
  if (S.cur) openPreview(S.cur);
});

$('#trackSearch').oninput = e => { S.q = fold(e.target.value).split(/\s+/).filter(Boolean); render(); };
$('#trackSearch').onkeydown = e => {
  if (e.key === 'Escape') { e.target.value = ''; S.q = []; render(); e.target.blur(); }
  if (e.key === 'Enter') {                         // Enter: open the first match in the preview
    const r = [...S.rows.values()].find(match); if (r) { openPreview(r.path); e.target.blur(); }
  }
};
document.addEventListener('keydown', e => {      // ⌘F: search the list
  if (e.metaKey && e.key.toLowerCase() === 'f') { e.preventDefault(); $('#trackSearch').focus(); $('#trackSearch').select(); }
});

/* ---------------- start ---------------- */
loadCrates().catch(e => info(esc(e.message)));
render(); poll(); welcome().catch(() => {});
if (location.hash.startsWith('#preview=')) openPreview(decodeURIComponent(location.hash.slice(9)));
if (location.hash === '#settings') setTimeout(() => $('#bSettings').click(), 300);
