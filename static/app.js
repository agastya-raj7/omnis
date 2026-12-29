'use strict';
/* Omnis portal — plain JavaScript, no external requests (CSP default-src 'self').
   Icon outlines from Lucide (ISC licence, https://lucide.dev). */

// ---------------------------------------------------------------- constants
let PUSH_SERVER = null;  // loaded after sign-in from /api/matrix/push-servers
// Remote sites reach Omnis over the Internet through nginx (HTTPS required).
let PUSH_SERVER_REMOTE = null;
const CONNECTION_WORDS = {lan: 'Office network — any IP on the office network', internet: 'Remote site over internet — HTTPS required, any IP'};
const REJECT_WORDS = {wrong_network: 'connected from outside the office network', not_https: 'did not use HTTPS',
  bad_credentials: 'wrong terminal ID or password', identity_mismatch: 'MAC address or device type did not match'};
const TZ = 'Asia/Kolkata';
const ICONS = {
  pencil: '<path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/><path d="m15 5 4 4"/>',
  'scan-line': '<path d="M3 7V5a2 2 0 0 1 2-2h2"/><path d="M17 3h2a2 2 0 0 1 2 2v2"/><path d="M21 17v2a2 2 0 0 1-2 2h-2"/><path d="M7 21H5a2 2 0 0 1-2-2v-2"/><path d="M7 12h10"/>',
  dashboard: '<rect width="7" height="9" x="3" y="3" rx="1"/><rect width="7" height="5" x="14" y="3" rx="1"/><rect width="7" height="9" x="14" y="12" rx="1"/><rect width="7" height="5" x="3" y="16" rx="1"/>',
  users: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
  face: '<path d="M3 7V5a2 2 0 0 1 2-2h2"/><path d="M17 3h2a2 2 0 0 1 2 2v2"/><path d="M21 17v2a2 2 0 0 1-2 2h-2"/><path d="M7 21H5a2 2 0 0 1-2-2v-2"/><path d="M8 14s1.5 2 4 2 4-2 4-2"/><path d="M9 9h.01"/><path d="M15 9h.01"/>',
  history: '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l4 2"/>',
  chart: '<path d="M3 3v16a2 2 0 0 0 2 2h16"/><path d="M18 17V9"/><path d="M13 17V5"/><path d="M8 17v-3"/>',
  monitor: '<path d="M18 8V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h8"/><path d="M10 19v-3.96 3.15"/><path d="M7 19h5"/><rect width="6" height="10" x="16" y="12" rx="2"/>',
  cloud: '<path d="M12 13v8l-4-4"/><path d="m12 21 4-4"/><path d="M4.393 15.269A7 7 0 1 1 15.71 8h1.79a4.5 4.5 0 0 1 2.436 8.284"/>',
  filter: '<path d="M22 3H2l8 9.46V19l4 2v-8.54L22 3Z"/>',
  search: '<path d="m21 21-4.34-4.34"/><circle cx="11" cy="11" r="8"/>',
  menu: '<path d="M4 5h16"/><path d="M4 12h16"/><path d="M4 19h16"/>',
  x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
  plus: '<path d="M5 12h14"/><path d="M12 5v14"/>',
  logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5"/><path d="M21 12H9"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  'check-circle': '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
  alert: '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
  info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
  copy: '<rect width="14" height="14" x="8" y="8" rx="2" ry="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>',
  external: '<path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
  'chevron-right': '<path d="m9 18 6-6-6-6"/>',
  'chevron-down': '<path d="m6 9 6 6 6-6"/>',
  'arrow-left': '<path d="m12 19-7-7 7-7"/><path d="M19 12H5"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/><path d="M12 15V3"/>',
  loader: '<path d="M21 12a9 9 0 1 1-6.219-8.56"/>',
  clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
  shield: '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>',
  briefcase: '<path d="M16 20V4a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16"/><rect width="20" height="14" x="2" y="6" rx="2"/>',
  'map-pin': '<path d="M20 10c0 4.993-5.539 10.193-7.399 11.799a1 1 0 0 1-1.202 0C9.539 20.193 4 14.993 4 10a8 8 0 0 1 16 0"/><circle cx="12" cy="10" r="3"/>',
  mail: '<rect width="20" height="16" x="2" y="4" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/>',
  list: '<path d="M3 12h.01"/><path d="M3 18h.01"/><path d="M3 6h.01"/><path d="M8 12h13"/><path d="M8 18h13"/><path d="M8 6h13"/>',
  upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5"/><path d="M12 3v12"/>',
  trash: '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/><path d="M10 11v6"/><path d="M14 11v6"/>',
  key: '<path d="m15.5 7.5 2.3 2.3a1 1 0 0 0 1.4 0l2.1-2.1a1 1 0 0 0 0-1.4L19 4"/><path d="m21 2-9.6 9.6"/><circle cx="7.5" cy="15.5" r="5.5"/>',
  wifi: '<path d="M12 20h.01"/><path d="M2 8.82a15 15 0 0 1 20 0"/><path d="M5 12.859a10 10 0 0 1 14 0"/><path d="M8.5 16.429a5 5 0 0 1 7 0"/>',
};
const svgNS = 'http://www.w3.org/2000/svg';
function icon(name) {
  const svg = document.createElementNS(svgNS, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('class', 'i'); svg.setAttribute('aria-hidden', 'true');
  svg.innerHTML = ICONS[name] || '';
  return svg;
}
function hydrateIcons(root = document) {
  for (const holder of root.querySelectorAll('[data-icon]')) {
    if (holder.className) { holder.append(icon(holder.dataset.icon)); holder.removeAttribute('data-icon'); }
    else holder.replaceWith(icon(holder.dataset.icon));
  }
}

// ---------------------------------------------------------------- tiny DOM helpers
const $ = id => document.getElementById(id);
function h(tag, props, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === 'class') node.className = value;
    else if (key === 'text') node.textContent = value;
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key in node && typeof value !== 'string') node[key] = value;
    else node.setAttribute(key, value === true ? '' : value);
  }
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}
const params = data => new URLSearchParams(Object.entries(data).filter(([, v]) => v !== '' && v !== undefined && v !== null));
function navLink(label, href, cls = '') { return h('a', {href, class: cls, 'data-nav': ''}, label); }
function emptyRow(body, columns, title, detail = '', action = null) {
  body.append(h('tr', {}, h('td', {class: 'empty', colSpan: columns}, h('strong', {}, title), detail, action ? h('div', {class: 'btn-row', style: null}, action) : null)));
}
function pill(label, tone = '', opts = {}) { return h('span', {class: `pill ${tone}${opts.busy ? ' busy' : ''}${opts.plain ? ' plain' : ''}${opts.big ? ' big' : ''}`}, label); }
function reason(text, extra) { return h('p', {class: 'reason'}, icon('info'), h('span', {}, text, extra ? [' ', extra] : null)); }
function progress(tone, title, detail, iconName) {
  const names = {ok: 'check-circle', bad: 'alert', warn: 'alert', busy: 'loader', info: 'info'};
  return h('div', {class: `progress ${tone}`, role: 'status'}, icon(iconName || names[tone] || 'info'), h('div', {}, h('strong', {}, title), detail ? h('span', {}, detail) : null));
}

// ---------------------------------------------------------------- time
const dateFmt = new Intl.DateTimeFormat('en-IN', {timeZone: TZ, day: 'numeric', month: 'short', year: 'numeric'});
const clockFmt = new Intl.DateTimeFormat('en-IN', {timeZone: TZ, hour: 'numeric', minute: '2-digit'});
const clockSecFmt = new Intl.DateTimeFormat('en-IN', {timeZone: TZ, hour: 'numeric', minute: '2-digit', second: '2-digit'});
const isoDay = new Intl.DateTimeFormat('en-CA', {timeZone: TZ, year: 'numeric', month: '2-digit', day: '2-digit'});
const stamp = v => v ? `${dateFmt.format(new Date(v))}, ${clockFmt.format(new Date(v))}` : '—';
const stampSec = v => v ? `${dateFmt.format(new Date(v))}, ${clockSecFmt.format(new Date(v))}` : '—';
const todayIST = () => isoDay.format(new Date());
function addDays(day, n) { const d = new Date(day + 'T00:00:00Z'); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); }
function relTime(value) {
  if (!value) return 'never';
  const then = new Date(value), seconds = Math.round((Date.now() - then) / 1000);
  if (seconds < 45) return 'just now';
  if (seconds < 3600) return `${Math.max(1, Math.round(seconds / 60))} min ago`;
  const day = isoDay.format(then), today = todayIST();
  if (day === today) return seconds < 6 * 3600 ? `${Math.round(seconds / 3600)} h ago` : `today, ${clockFmt.format(then)}`;
  if (day === addDays(today, -1)) return `yesterday, ${clockFmt.format(then)}`;
  return stamp(value);
}
function timeCell(value) { return h('time', {datetime: value || '', title: stampSec(value)}, relTime(value)); }
function prettyDay(day) { return day ? new Intl.DateTimeFormat('en-IN', {timeZone: 'UTC', weekday: 'short', day: 'numeric', month: 'short', year: 'numeric'}).format(new Date(day + 'T00:00:00Z')) : 'Whole period'; }

// ---------------------------------------------------------------- toasts
function toast(text, kind = 'ok', timeout = 5000) {
  const box = h('div', {class: `toast ${kind === 'error' ? 'error' : ''}`, role: kind === 'error' ? 'alert' : null},
    icon(kind === 'error' ? 'alert' : 'check-circle'), h('p', {}, text));
  const close = h('button', {type: 'button', 'aria-label': 'Dismiss', onclick: () => box.remove()}, icon('x'));
  box.append(close);
  $('toasts').append(box);
  if (timeout) setTimeout(() => box.remove(), kind === 'error' ? Math.max(timeout, 9000) : timeout);
}
const fail = error => { if (token) toast(error.message, 'error'); };

// ---------------------------------------------------------------- API
// `token` is a signed-in flag; the real session lives in an HttpOnly cookie the page cannot read.
let me = null;
const can = permission => !!me && me.permissions.includes(permission);
const canAny = list => list.split(' ').some(can);
let token = '', sessionId = 0, navigation = 0, current = {page: 'overview'}, lastRefresh = 0, refreshing = false;
async function api(path, options = {}) {
  const session = sessionId;
  let response;
  try {
    response = await fetch(path, {signal: AbortSignal.timeout(options.timeout || 15000), ...options,
      credentials: 'same-origin', headers: {'X-Omnis-Request': '1', ...(options.body ? {'Content-Type': options.contentType || 'application/json'} : {})}});
  } catch (error) {
    throw Error(error.name === 'TimeoutError' ? 'Omnis took too long to answer. Check the connection and try again.' : 'Could not reach Omnis. Check the network connection.');
  }
  if (session !== sessionId) throw Error('You were signed out. Please try again.');
  if (!response.ok) {
    let data = {}; try { data = await response.json(); } catch { /* not JSON */ }
    let text = data.error || data.detail || 'Something went wrong. Please try again.';
    if (Array.isArray(text)) text = 'Some values are missing or invalid.';
    if (response.status === 401 && token && !document.body.classList.contains('is-locked') && !path.startsWith('/api/auth/')) { setTimeout(() => signOut('Your session has ended. Please sign in again.', false), 0); }
    const error = Error(text); error.status = response.status; throw error;
  }
  return response;
}
async function get(path) { const s = sessionId; const v = await (await api(path)).json(); if (s !== sessionId) throw Error('Signed out.'); return v; }
async function send(path, data, method = 'POST') {
  const s = sessionId;
  const v = await (await api(path, {method, ...(data === undefined ? {} : {body: JSON.stringify(data)})})).json();
  if (s !== sessionId) throw Error('Signed out.'); return v;
}
async function download(path, filename, timeout = 60000) {
  const response = await api(path, {timeout});
  const blob = await response.blob();
  const url = URL.createObjectURL(blob), anchor = h('a', {href: url, download: filename});
  document.body.append(anchor); anchor.click(); anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
  return response;
}
// Button that disables itself while its action runs; failures become toasts.
function busyButton(button, action) {
  button.addEventListener('click', async event => {
    event.preventDefault();
    if (button.disabled) return;
    button.disabled = true; button.setAttribute('aria-busy', 'true');
    try { await action(); } catch (error) { fail(error); } finally { button.disabled = false; button.removeAttribute('aria-busy'); }
  });
  return button;
}

// ---------------------------------------------------------------- plain-language labels
const OP_LABEL = {user_sync: 'Add / update on terminal', enroll_face: 'Capture face', enroll_finger: 'Capture fingerprint', enroll_card: 'Register card'};
const CAPTURE_NOUN = {enroll_face: 'face', enroll_finger: 'fingerprint', enroll_card: 'card'};
function opStatus(op, online = true) {
  switch (op.state) {
    case 'queued': return online ? ['Waiting to send', 'info', true] : ['Waiting — terminal offline', 'warn', false];
    case 'sent': return ['Terminal working on it', 'info', true];
    case 'succeeded': return ['Confirmed by terminal', 'ok', false];
    case 'failed': return ['Failed', 'bad', false];
    case 'uncertain': return ['Result unknown', 'warn', false];
    case 'cancelled': return ['Cancelled', '', false];
    default: return [op.state, '', false];
  }
}
function opResult(op) {
  if (!op.result) return op.state === 'uncertain' ? 'The terminal reconnected mid-request. Check the terminal before trying again.' : '';
  try {
    const data = JSON.parse(op.result);
    if (!data.device_status) return 'The terminal reported that it could not complete this.';
    return data.credential_count === undefined ? 'Done' : `${data.credential_count} ${CAPTURE_NOUN[op.kind] || 'credential'}${data.credential_count === 1 ? '' : 's'} stored on the terminal`;
  } catch { return op.result; }
}
const SYNC_WORDS = {succeeded: ['On terminal', 'ok'], queued: ['Sending…', 'info'], sent: ['Sending…', 'info'], stale: ['Needs update', 'warn'], failed: ['Update failed', 'bad'], not_sent: ['Not sent yet', '']};
function isOnline(device) { return device && device.status === 'online'; }
function formatMac(serial) { return (serial || '').match(/.{1,2}/g)?.join(':') || ''; }
function terminalUrl(address) { return `http://${address.includes(':') ? `[${address}]` : address}/`; }

// ---------------------------------------------------------------- shared data
async function terminalsData() {
  const [matrix, devices] = await Promise.all([get('/api/matrix/devices'), get('/api/devices')]);
  const byId = new Map(devices.map(d => [d.id, d]));
  return {
    matrix: matrix.map(m => ({...m, status: byId.get(m.device_id)?.status || 'never_seen', last_punch: byId.get(m.device_id)?.last_punch || null})),
    simulators: devices.filter(d => d.source === 'simulator'), devices,
  };
}
function statusPill(device, big = false) {
  if (device.status === 'online') return pill('Online', 'ok', {big});
  if (device.status === 'never_seen') return pill('Not connected yet', 'warn', {big});
  return pill('Offline', 'bad', {big});
}
let siteOptionsLoaded = false, siteList = [];
// Site fields are drop-downs fed by the master list (only sites this user may use).
async function loadSiteOptions() {
  if (!siteOptionsLoaded) {
    try { siteList = await get('/api/sites'); siteOptionsLoaded = true; } catch { /* keep previous list */ }
  }
  renderEmployeeSites();
  for (const select of document.querySelectorAll('select.site-select')) {
    const keep = select.value || select.dataset.current || '';
    const active = siteList.filter(site => site.active);
    select.replaceChildren(h('option', {value: ''}, active.length ? 'Choose a site…' : 'No sites yet — ask an Owner to add one'),
      ...active.map(site => h('option', {value: site.name}, site.name)));
    setSite(select, keep);
  }
}
// Contractor fields are drop-downs fed by the master list; a record keeps its current value even if inactive.
let contractorMaster = null;
async function contractorNames(fresh = false) {
  if (!contractorMaster || fresh) { try { contractorMaster = await get('/api/contractors'); } catch { contractorMaster = contractorMaster || []; } }
  return contractorMaster;
}
function fillContractorSelect(select, current, emptyLabel) {
  const build = (list, chosen = current) => {
    const names = list.filter(c => c.active).map(c => c.name);
    for (const extra of [current, chosen]) if (extra && !names.includes(extra)) names.push(extra);
    select.replaceChildren(h('option', {value: ''}, emptyLabel), ...names.map(name => h('option', {value: name}, name)));
    select.value = chosen;
  };
  build(contractorMaster || (current ? [{name: current, active: 1}] : []));
  contractorNames(true).then(list => build(list, select.value));
}
// Employee sites: tick boxes; order of ticking decides the main (first) site.
let employeeSiteOrder = [];
function renderEmployeeSites() {
  const box = $('employee-sites'); if (!box) return;
  const names = [...new Set([...siteList.filter(s => s.active).map(s => s.name), ...employeeSiteOrder])];
  const editable = can('employees.edit');
  box.replaceChildren(...(names.length ? names.map(name => {
    const inactive = !siteList.some(s => s.name === name && s.active);
    const input = h('input', {type: 'checkbox', value: name, checked: employeeSiteOrder.includes(name), disabled: !editable, onchange: event => {
      if (event.target.checked) employeeSiteOrder.push(name); else employeeSiteOrder = employeeSiteOrder.filter(s => s !== name);
      editorDirty = true; renderEmployeeSites(); }});
    return h('label', {class: 'check'}, input, name + (inactive ? ' (inactive)' : ''), employeeSiteOrder[0] === name ? h('span', {class: 'main-tag'}, 'Main') : null);
  }) : [h('p', {class: 'muted'}, 'No sites yet — an Owner can add them under Administration → Sites.')]));
}
function setSite(select, value) {
  select.dataset.current = value || '';
  if (value && ![...select.options].some(option => option.value === value)) select.append(h('option', {value}, `${value} (inactive)`));
  select.value = value || '';
}

// ---------------------------------------------------------------- employee picker (accessible combobox)
let pickerCount = 0;
function makePicker(container, {inputId, placeholder = 'Type a name or employee ID', onChange = () => {}}) {
  const listId = `picker-list-${++pickerCount}`;
  const input = h('input', {id: inputId, type: 'text', autocomplete: 'off', placeholder, role: 'combobox', 'aria-autocomplete': 'list', 'aria-expanded': 'false', 'aria-controls': listId});
  const clear = h('button', {type: 'button', class: 'btn ghost small', hidden: true}, 'Clear');
  const list = h('ul', {id: listId, class: 'picker-list', role: 'listbox', hidden: true});
  const row = h('div', {class: 'picker-row'}, input, clear);
  container.replaceChildren(row, list);
  let selected = null, items = [], active = -1, timer = null, request = 0;
  const label = e => `${e.name} · ${e.id}`;
  function close() { list.hidden = true; input.setAttribute('aria-expanded', 'false'); input.removeAttribute('aria-activedescendant'); active = -1; }
  function render() {
    list.replaceChildren();
    if (!items.length) list.append(h('li', {class: 'note', role: 'option', 'aria-disabled': 'true'}, input.value.trim() ? 'No employee matches that.' : 'No employees yet.'));
    items.forEach((employee, index) => {
      list.append(h('li', {id: `${listId}-${index}`, role: 'option', 'aria-selected': String(index === active),
        onmousedown: event => { event.preventDefault(); choose(employee); }}, employee.name, h('span', {}, employee.id)));
    });
    list.hidden = false; input.setAttribute('aria-expanded', 'true');
    if (active >= 0) { input.setAttribute('aria-activedescendant', `${listId}-${active}`); $(`${listId}-${active}`)?.scrollIntoView({block: 'nearest'}); }
  }
  async function search() {
    const term = input.value.trim(), mine = ++request;
    try {
      const data = await get(`/api/employees?${params({search: term, limit: 8})}`);
      if (mine !== request || document.activeElement !== input) return;
      items = data.items; active = items.length ? 0 : -1; render();
    } catch { /* ignore transient search errors */ }
  }
  function choose(employee, silent = false) {
    selected = employee; input.value = employee ? label(employee) : ''; clear.hidden = !employee; close();
    if (!silent) onChange(employee);
  }
  input.addEventListener('input', () => {
    if (selected) { selected = null; clear.hidden = true; onChange(null); }
    clearTimeout(timer); timer = setTimeout(search, 200);
  });
  input.addEventListener('focus', () => { if (!selected) { clearTimeout(timer); timer = setTimeout(search, 50); } else input.select(); });
  input.addEventListener('blur', () => setTimeout(close, 120));
  input.addEventListener('keydown', event => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (list.hidden) { search(); return; }
      if (!items.length) return;
      active = (active + (event.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length; render();
    } else if (event.key === 'Enter') {
      if (!list.hidden && items[active]) { event.preventDefault(); choose(items[active]); }
    } else if (event.key === 'Escape') {
      if (!list.hidden) { event.preventDefault(); event.stopPropagation(); close(); }
    }
  });
  clear.addEventListener('click', () => { choose(null); input.focus(); });
  return {get value() { return selected; }, set(employee) { choose(employee, true); }, input};
}

// ---------------------------------------------------------------- routing
const PAGES = {
  '/': ['overview', 'Overview', 'Today’s attendance and terminal health.'],
  '/employees': ['employees', 'Employees', 'Everyone registered in Omnis. Select a person to open their profile.'],
  '/terminals': ['terminals', 'Terminals', 'Attendance terminals, their connection and settings.'],
  '/enrolment': ['enrolment', 'Face enrolment', 'Choose the person and the terminal, then press one button.'],
  '/punches': ['punches', 'Punch history', 'Every punch received from the terminals, newest first. Times are India time (IST).'],
  '/reports': ['reports', 'Reports', 'Attendance summaries and the monthly payroll file.'],
  '/offline-registrations': ['offline-registrations', 'Users from terminals', 'People enrolled directly on a terminal, waiting to be linked in Omnis.'],
  '/settings/users': ['settings-users', 'Users & roles', 'Who can sign in to Omnis, their role and which sites they see.'],
  '/settings/sites': ['settings-sites', 'Sites', 'The master list of sites used for employees, terminals and access.'],
  '/settings/contractors': ['settings-contractors', 'Contractors', 'The master list of contractors used for employees and contractor-limited users.'],
  '/settings/email': ['settings-email', 'Email', 'Outgoing email for invitations, password resets and security notices.'],
  '/settings/hrms': ['settings-hrms', 'HRMS feed', 'The read-only punch feed PeoplePro pulls from Omnis.'],
  '/settings/audit': ['settings-audit', 'Audit log', 'Who did what, newest first.'],
  '/profile': ['profile', 'My profile', 'Your account, password and two-step sign-in.'],
};
const PAGE_PERMS = {overview: 'dashboard.view', employees: 'employees.view', 'employee-editor': 'employees.view', terminals: 'terminals.view',
  enrolment: 'enrolment.run', punches: 'punches.view', reports: 'reports.view', 'offline-registrations': 'offline.import',
  'settings-users': 'users.manage', 'settings-sites': 'sites.manage', 'settings-contractors': 'sites.manage', 'settings-email': 'settings.manage', 'settings-hrms': 'settings.manage', 'settings-audit': 'audit.view'};
const pageAllowed = page => !PAGE_PERMS[page] || can(PAGE_PERMS[page]);
function homePath() {
  const first = Object.entries(PAGES).find(([, [page]]) => pageAllowed(page));
  return first ? first[0] : '/profile';
}
function applyPerms(root = document) {
  for (const el of root.querySelectorAll('[data-perm]')) el.hidden = !canAny(el.dataset.perm);
}
function routeInfo() {
  const path = location.pathname, query = new URLSearchParams(location.search);
  if (path === '/settings') return routeInfoFor('/settings/users');
  if (path === '/employees/new') return {page: 'employee-editor', id: null, title: 'Add employee', subtitle: 'Create the profile, then set the person up on a terminal.'};
  const edit = path.match(/^\/employees\/([^/]+)\/edit$/);
  if (edit) return {page: 'employee-editor', id: decodeURIComponent(edit[1]), title: 'Employee profile', subtitle: 'Profile details and terminal set-up.'};
  const [page, title, subtitle] = PAGES[path] || PAGES['/'];
  return {page, title, subtitle, employee: query.get('employee') || '', device: query.get('device') || ''};
}
function routeInfoFor(path) { const [page, title, subtitle] = PAGES[path]; return {page, title, subtitle}; }
function navigate(url, replace = false) {
  history[replace ? 'replaceState' : 'pushState'](null, '', url);
  window.scrollTo(0, 0); closeSidebar(); void route();
}
document.addEventListener('click', event => {
  const anchor = event.target.closest('a[data-nav]');
  if (!anchor || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault(); navigate(anchor.pathname + anchor.search);
});
window.addEventListener('popstate', () => void route());

const LOADERS = {
  'settings-users': () => loadUsers(), 'settings-sites': () => loadSites(), 'settings-contractors': () => loadContractors(), 'settings-email': loadEmailSettings, 'settings-hrms': loadHrmsFeed,
  'settings-audit': first => loadAudit(first), profile: loadProfile, 'no-access': async () => {},
  overview: loadOverview, employees: () => loadEmployees(), 'employee-editor': loadEditor, terminals: loadTerminals,
  enrolment: loadEnrolment, punches: first => loadPunches(first), reports: loadReportsPage, 'offline-registrations': first => loadOffline(first),
};
async function route() {
  const generation = ++navigation;
  current = routeInfo();
  document.body.classList.toggle('is-locked', !token);
  $('login-view').hidden = !!token; $('app').hidden = !token;
  if (!token) { showAuthForPath(); return; }
  if (['/setup', '/reset', '/forgot'].includes(location.pathname)) { history.replaceState(null, '', homePath()); current = routeInfo(); }
  if (location.pathname === '/' && !can('dashboard.view')) { history.replaceState(null, '', homePath()); current = routeInfo(); }
  if (!pageAllowed(current.page)) current = {...current, page: 'no-access', title: 'No access', subtitle: ''};
  applyPerms();
  $('page-title').textContent = current.title; $('page-subtitle').textContent = current.subtitle;
  document.title = `${current.title} · Omnis`;
  for (const section of document.querySelectorAll('[data-page]')) section.hidden = section.dataset.page !== current.page;
  for (const actions of document.querySelectorAll('[data-actions]')) actions.hidden = actions.dataset.actions !== current.page;
  const navPath = current.page === 'employee-editor' ? '/employees' : location.pathname === '/settings' ? '/settings/users' : location.pathname;
  for (const anchor of document.querySelectorAll('.shell-nav a')) {
    if (anchor.dataset.match === navPath) anchor.setAttribute('aria-current', 'page'); else anchor.removeAttribute('aria-current');
  }
  $('updated').textContent = '';
  lastRefresh = 0;
  if (generation === navigation) await refresh(true);
}
async function refresh(first = false, auto = false) {
  const generation = navigation, loader = LOADERS[current.page];
  if (!token || !loader || (refreshing && !first)) return;
  refreshing = true;
  try {
    await loader(first);
    if (generation === navigation) { lastRefresh = Date.now(); paintUpdated(); }
  } catch (error) {
    if (generation !== navigation) return;
    if (auto) { lastRefresh = Date.now(); $('updated').textContent = 'Couldn’t update — will retry'; $('updated').classList.add('stale'); }
    else fail(error);
  } finally { if (generation === navigation) refreshing = false; }
}
function paintUpdated() {
  if (!lastRefresh) return;
  const age = (Date.now() - lastRefresh) / 1000;
  $('updated').textContent = age < 10 ? 'Updated just now' : `Updated ${relTime(new Date(lastRefresh).toISOString())}`;
  $('updated').classList.toggle('stale', age > 180);
}
// Auto-refresh live pages; pause when the tab is hidden or the operator is typing/in a dialog.
const AUTO = {overview: 30, terminals: 20, enrolment: 15, 'employee-editor': 30, 'offline-registrations': 60};
setInterval(() => {
  if (!token) return;
  paintUpdated();
  if (document.hidden || refreshing || document.querySelector('dialog[open]')) return;
  let interval = AUTO[current.page];
  if (current.page === 'enrolment' && enrol.active) interval = 3;
  if (current.page === 'employee-editor' && profileCopyRunning) interval = 3;
  if (!interval || Date.now() - lastRefresh < interval * 1000) return;
  const focused = document.activeElement;
  if (focused && focused.closest('main') && focused.matches('input:not([type=radio]),select,textarea')) return;
  void refresh(false, true);
}, 1000);
document.addEventListener('visibilitychange', () => { if (!document.hidden && token && Date.now() - lastRefresh > 15000) void refresh(); });

// ---------------------------------------------------------------- sign in / out
const AUTH_STEPS = ['login-form', 'mfa-form', 'mfa-setup-form', 'recovery-step', 'link-form', 'forgot-form'];
function showStep(id, title) {
  for (const step of AUTH_STEPS) $(step).hidden = step !== id;
  $('login-title').textContent = title;
  document.title = `${title} · Omnis`;
  setTimeout(() => $(id).querySelector('input:not([type=checkbox]),button')?.focus(), 0);
}
function authError(id, text) { $(id).textContent = text; $(id).hidden = !text; }
let linkToken = '';
function showAuthForPath() {
  const path = location.pathname, query = new URLSearchParams(location.search);
  if ((path === '/setup' || path === '/reset') && query.get('token')) {
    linkToken = query.get('token');
    history.replaceState(null, '', path);  // keep the secret out of history and screenshots
    void openLink();
  } else if ((path === '/setup' || path === '/reset') && linkToken) {
    void openLink();
  } else if (path === '/forgot') {
    $('forgot-status').hidden = true; showStep('forgot-form', 'Reset password');
  } else if ($('mfa-form').hidden && $('mfa-setup-form').hidden && $('recovery-step').hidden) {
    showStep('login-form', 'Sign in');
  }
}
async function openLink() {
  showStep('link-form', 'Choose your password'); authError('link-error', ''); $('link-lead').textContent = 'Checking your link…'; $('link-submit').disabled = true;
  try {
    const info = await get(`/api/auth/link?${params({token: linkToken})}`);
    $('link-lead').textContent = `${info.purpose === 'setup' ? 'Welcome' : 'Hello'}, ${info.name}. Choose ${info.purpose === 'setup' ? 'a' : 'a new'} password for ${info.email}.`;
    $('login-title').textContent = info.purpose === 'setup' ? 'Set up your account' : 'Choose a new password';
    $('link-submit').disabled = false;
  } catch (error) { $('link-lead').textContent = ''; authError('link-error', error.message); }
}
async function authPost(path, data, button) {
  button.disabled = true;
  try { return await send(path, data); } finally { button.disabled = false; }
}
$('login-form').addEventListener('submit', async event => {
  event.preventDefault(); authError('login-error', '');
  const email = $('login-email').value.trim(), password = $('login-password').value;
  if (!email || !password) { authError('login-error', 'Enter your email and password.'); return; }
  try {
    const result = await authPost('/api/auth/login', {email, password}, $('login-submit'));
    $('login-password').value = '';
    if (result.stage === 'mfa') await startMfa(result.methods || ['app']);
    else await startMfaSetup();
  } catch (error) { authError('login-error', error.message); }
});
let emailCodeTimer = 0;
async function startMfa(methods) {
  const app = methods.includes('app'), email = methods.includes('email');
  $('mfa-code').value = ''; authError('mfa-error', ''); $('mfa-email-status').textContent = '';
  clearInterval(emailCodeTimer); $('mfa-email-send').disabled = false;
  $('mfa-email-box').hidden = !email;
  $('mfa-help').hidden = !app;
  $('mfa-email-label').textContent = app ? 'Email me a code instead' : 'Email me a new code';
  $('mfa-lead').textContent = app && email ? 'Enter the 6-digit code from your authenticator app, or have a code emailed to you.'
    : email ? 'Omnis is emailing a 6-digit code to your address. Type it here to finish signing in.'
    : 'Open your authenticator app and enter the 6-digit code for Omnis.';
  showStep('mfa-form', 'Two-step sign-in');
  if (email && !app) await sendEmailCode();
}
async function sendEmailCode() {
  const button = $('mfa-email-send'), status = $('mfa-email-status');
  button.disabled = true; status.textContent = 'Sending…';
  let wait = 60;
  try {
    const result = await send('/api/auth/mfa/email');
    status.textContent = `Code sent. It works for ${result.minutes} minutes. Check your inbox and the spam folder.`;
    $('mfa-code').focus();
  } catch (error) {
    status.textContent = error.message;
    if (/expired/i.test(error.message)) { button.disabled = false; return; }
    wait = /just sent/i.test(error.message) ? 30 : 10;
  }
  const label = $('mfa-email-label'), text = label.textContent;
  clearInterval(emailCodeTimer);
  const tick = () => {
    if (wait <= 0) { clearInterval(emailCodeTimer); label.textContent = text; button.disabled = false; return; }
    label.textContent = `Send again in ${wait--} s`;
  };
  tick(); emailCodeTimer = setInterval(tick, 1000);
}
$('mfa-email-send').addEventListener('click', () => void sendEmailCode());
async function startMfaSetup() {
  authError('mfa-setup-error', ''); $('mfa-setup-code').value = '';
  const info = await get('/api/auth/mfa/setup');
  $('mfa-secret').textContent = info.secret.match(/.{1,4}/g).join(' '); $('mfa-account').textContent = info.email;
  $('mfa-qr').src = `/api/auth/mfa/qr.svg?v=${Date.now()}`;
  showStep('mfa-setup-form', 'Protect your account');
}
$('mfa-form').addEventListener('submit', async event => {
  event.preventDefault(); authError('mfa-error', '');
  try { await authPost('/api/auth/mfa', {code: $('mfa-code').value.trim()}, $('mfa-submit')); await enterApp(); }
  catch (error) {
    authError('mfa-error', error.message);
    if (/expired|locked/i.test(error.message)) setTimeout(() => { showStep('login-form', 'Sign in'); authError('login-error', error.message); }, 1500);
  }
});
$('mfa-setup-form').addEventListener('submit', async event => {
  event.preventDefault(); authError('mfa-setup-error', '');
  try {
    const result = await authPost('/api/auth/mfa/setup', {code: $('mfa-setup-code').value.replace(/\s/g, '')}, $('mfa-setup-submit'));
    showRecoveryCodes(result.recovery_codes);
  } catch (error) { authError('mfa-setup-error', error.message); }
});
function showRecoveryCodes(codes) {
  $('recovery-codes').replaceChildren(...codes.map(code => h('li', {}, code)));
  $('recovery-saved').checked = false; $('recovery-continue').disabled = true;
  $('recovery-copy').onclick = () => navigator.clipboard.writeText(codes.join('\n')).then(() => toast('Recovery codes copied.'), () => toast('Copy failed; write them down instead.', 'error'));
  $('recovery-download').onclick = () => {
    const url = URL.createObjectURL(new Blob([`Omnis recovery codes\nEach code works once.\n\n${codes.join('\n')}\n`], {type: 'text/plain'}));
    const a = h('a', {href: url, download: 'omnis-recovery-codes.txt'}); document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 2000);
  };
  showStep('recovery-step', 'Save your recovery codes');
}
$('recovery-saved').addEventListener('change', () => { $('recovery-continue').disabled = !$('recovery-saved').checked; });
$('recovery-continue').addEventListener('click', () => void enterApp());
$('link-form').addEventListener('submit', async event => {
  event.preventDefault(); authError('link-error', '');
  if ($('link-password').value !== $('link-confirm').value) { authError('link-error', 'The two passwords don’t match.'); return; }
  try {
    const result = await authPost('/api/auth/link', {token: linkToken, password: $('link-password').value}, $('link-submit'));
    linkToken = ''; $('link-password').value = ''; $('link-confirm').value = '';
    history.replaceState(null, '', '/');
    $('login-email').value = result.email;
    showStep('login-form', 'Sign in');
    authError('login-error', ''); toast(result.purpose === 'setup' ? 'Password saved. Sign in to finish setting up.' : 'Password changed. Sign in with the new password.');
  } catch (error) { authError('link-error', error.message); }
});
$('forgot-link').addEventListener('click', event => { event.preventDefault(); history.pushState(null, '', '/forgot'); showAuthForPath(); });
document.querySelector('[data-auth-home]').addEventListener('click', event => { event.preventDefault(); history.pushState(null, '', '/'); showStep('login-form', 'Sign in'); });
for (const button of document.querySelectorAll('[data-auth-restart]')) button.addEventListener('click', () => { void send('/api/auth/logout').catch(() => {}); showStep('login-form', 'Sign in'); });
$('forgot-form').addEventListener('submit', async event => {
  event.preventDefault();
  try {
    const result = await authPost('/api/auth/forgot', {email: $('forgot-email').value.trim()}, $('forgot-submit'));
    $('forgot-status').textContent = result.message; $('forgot-status').hidden = false;
  } catch (error) { $('forgot-status').textContent = error.message; $('forgot-status').hidden = false; }
});
async function loadMe() {
  me = await get('/api/auth/me');
  token = 'session';
  $('me-name').textContent = me.name; $('me-role').textContent = me.role_label;
  $('me-avatar').textContent = me.name.split(/\s+/).map(w => w[0]).join('').slice(0, 2).toUpperCase();
  siteOptionsLoaded = false;
}
async function enterApp() {
  const session = ++sessionId;
  try { await loadMe(); } catch (error) { if (session === sessionId) { showStep('login-form', 'Sign in'); authError('login-error', error.message); } return; }
  if (session !== sessionId) return;
  for (const step of AUTH_STEPS) $(step).hidden = step !== 'login-form';
  if (['/', '/setup', '/reset', '/forgot'].includes(location.pathname)) history.replaceState(null, '', homePath());
  await route();
  $('main-content').focus({preventScroll: true});
}
async function boot() {
  hydrateIcons();
  try { await loadMe(); } catch { token = ''; me = null; }
  await route();
}
function signOut(note, tellServer = true) {
  if (tellServer && token) void api('/api/auth/logout', {method: 'POST'}).catch(() => {});
  sessionId++; navigation++; token = ''; me = null;
  for (const dialog of document.querySelectorAll('dialog[open]')) dialog.close();
  for (const id of ['employees', 'devices', 'terminal-cards', 'punches', 'operations', 'profile-assignments', 'profile-face', 'offline-users', 'offline-jobs',
    'overview-terminals', 'overview-punches', 'attention-list', 'report-rows', 'report-head', 'enrol-flow', 'enrol-terminals', 'matrix-secret', 'device-secret'])
    $(id).replaceChildren();
  for (const form of document.querySelectorAll('#app form, dialog form')) form.reset();
  $('device-secret').hidden = true; $('matrix-secret').hidden = true; $('matrix-form').hidden = false;
  Object.assign(enrol, {employee: null, deviceId: '', active: false, history: [], chain: null, employeeOps: []});
  enrolPicker.set(null); punchPicker.set(null); reportPicker.set(null);
  employeeVersion = null; employeeNext = null; offlineReview = null; reportQuery = null; reportNext = null; siteOptionsLoaded = false; reportOptionsLoaded = false;
  $('toasts').replaceChildren();
  history.replaceState(null, '', '/');
  showStep('login-form', 'Sign in');
  void route();
  if (note) { $('login-error').textContent = note; $('login-error').hidden = false; }
}
$('logout').addEventListener('click', () => signOut());

// ---------------------------------------------------------------- sidebar (mobile drawer)
const narrow = matchMedia('(max-width: 860px)');
function syncSidebar() { const open = $('sidebar').classList.contains('open'); $('sidebar').inert = narrow.matches && !open; $('scrim').hidden = !(narrow.matches && open); $('menu-btn').setAttribute('aria-expanded', String(open)); }
function openSidebar() { $('sidebar').classList.add('open'); syncSidebar(); $('sidebar').querySelector('.shell-nav a')?.focus(); }
function closeSidebar(returnFocus = false) { if (!$('sidebar').classList.contains('open')) return; $('sidebar').classList.remove('open'); syncSidebar(); if (returnFocus) $('menu-btn').focus(); }
$('menu-btn').addEventListener('click', openSidebar);
$('sidebar-close').addEventListener('click', () => closeSidebar(true));
$('scrim').addEventListener('click', () => closeSidebar(true));
narrow.addEventListener('change', () => { $('sidebar').classList.remove('open'); syncSidebar(); });
document.addEventListener('keydown', event => { if (event.key === 'Escape' && $('sidebar').classList.contains('open')) closeSidebar(true); });
syncSidebar();

// ---------------------------------------------------------------- dialogs
function openDialog(dialog) { dialog.showModal(); document.body.classList.add('dialog-open'); }
for (const dialog of document.querySelectorAll('dialog')) {
  dialog.addEventListener('close', () => { if (!document.querySelector('dialog[open]')) document.body.classList.remove('dialog-open'); });
  dialog.addEventListener('click', event => { if (event.target.closest('[data-close]')) dialog.close(); });
}

// ---------------------------------------------------------------- search palette (Ctrl/Cmd + K)
const PALETTE_ACTIONS = [
  ...Object.entries(PAGES).map(([path, [page, title]]) => ({label: title, hint: 'Page', perm: PAGE_PERMS[page], go: () => navigate(path)})),
  {label: 'Add employee', hint: 'Action', perm: 'employees.edit', go: () => navigate('/employees/new')},
  {label: 'Enrol a face', hint: 'Action', perm: 'enrolment.run', go: () => navigate('/enrolment')},
  {label: 'Add Matrix terminal', hint: 'Action', go: () => { navigate('/terminals'); setTimeout(openMatrixDialog, 50); }},
];
let paletteItems = [], paletteActive = 0, paletteRequest = 0, paletteTimer = null;
$('palette-key').textContent = /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘ K' : 'Ctrl K';
function openPalette() { if (!token) return; closeSidebar(); $('palette-input').value = ''; renderPalette([]); openDialog($('palette')); $('palette-input').focus(); }
function renderPalette(employees) {
  const term = $('palette-input').value.trim().toLowerCase();
  const actions = PALETTE_ACTIONS.filter(item => (!item.perm || can(item.perm)) && item.label.toLowerCase().includes(term));
  paletteItems = [...actions, ...employees.map(e => ({label: e.name, hint: e.id, go: () => navigate(`/employees/${encodeURIComponent(e.id)}/edit`), employee: true}))];
  paletteActive = Math.min(paletteActive, Math.max(0, paletteItems.length - 1));
  const list = $('palette-list'); list.replaceChildren();
  if (!paletteItems.length) list.append(h('li', {class: 'group'}, term ? 'Nothing matches' : ''));
  let lastGroup = '';
  paletteItems.forEach((item, index) => {
    const group = item.employee ? 'Employees' : 'Pages & actions';
    if (group !== lastGroup) { list.append(h('li', {class: 'group', role: 'presentation'}, group)); lastGroup = group; }
    list.append(h('li', {id: `pal-${index}`, role: 'option', 'aria-selected': String(index === paletteActive),
      onclick: () => { $('palette').close(); item.go(); }}, item.label, h('small', {}, item.hint)));
  });
  $('palette-input').setAttribute('aria-activedescendant', paletteItems.length ? `pal-${paletteActive}` : '');
}
$('palette-input').addEventListener('input', () => {
  paletteActive = 0; renderPalette([]);
  clearTimeout(paletteTimer);
  const term = $('palette-input').value.trim();
  if (!term) return;
  paletteTimer = setTimeout(async () => {
    const mine = ++paletteRequest;
    try { const data = await get(`/api/employees?${params({search: term, limit: 6})}`); if (mine === paletteRequest) renderPalette(data.items); } catch { /* ignore */ }
  }, 200);
});
$('palette-input').addEventListener('keydown', event => {
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault(); if (!paletteItems.length) return;
    paletteActive = (paletteActive + (event.key === 'ArrowDown' ? 1 : -1) + paletteItems.length) % paletteItems.length;
    for (const li of $('palette-list').querySelectorAll('[role=option]')) li.setAttribute('aria-selected', String(li.id === `pal-${paletteActive}`));
    $('palette-input').setAttribute('aria-activedescendant', `pal-${paletteActive}`); $(`pal-${paletteActive}`)?.scrollIntoView({block: 'nearest'});
  } else if (event.key === 'Enter' && paletteItems[paletteActive]) {
    event.preventDefault(); const item = paletteItems[paletteActive]; $('palette').close(); item.go();
  }
});
$('open-palette').addEventListener('click', openPalette);
document.addEventListener('keydown', event => {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k' && token) {
    event.preventDefault(); if ($('palette').open) $('palette').close(); else openPalette();
  }
});

// ================================================================ OVERVIEW
async function loadOverview() {
  const generation = navigation;
  const [today, terms, operations, recent, offline] = await Promise.all([
    get('/api/overview/today'),
    can('terminals.view') ? terminalsData() : Promise.resolve({matrix: [], simulators: [], devices: []}),
    canAny('employees.view terminals.view') ? get('/api/operations') : Promise.resolve([]),
    can('punches.view') ? get('/api/punches?limit=8') : Promise.resolve([]),
    can('offline.import') ? get('/api/offline-registrations?status=pending&limit=200').catch(() => ({items: []})) : Promise.resolve({items: []}),
  ]);
  if (generation !== navigation) return;
  $('t-punches').textContent = today.punches.toLocaleString('en-IN');
  $('t-punches-sub').textContent = today.punches ? `${today.in_count} in · ${today.out_count} out` : 'No punches yet today';
  $('t-people').textContent = today.employees.toLocaleString('en-IN');
  $('t-people-sub').textContent = today.unknown_people ? `+ ${today.unknown_people} not linked to an employee` : 'Linked employees';
  const matrix = terms.matrix, online = matrix.filter(isOnline);
  $('t-terminals').textContent = matrix.length ? `${online.length} of ${matrix.length}` : '0';
  const offlineTerms = matrix.filter(d => !isOnline(d));
  $('t-terminals-sub').textContent = !matrix.length ? 'No terminals registered' : offlineTerms.length ? `${offlineTerms.length} offline` : 'All online';
  $('t-terminals-tile').className = `tile ${!matrix.length ? '' : offlineTerms.length ? 'bad' : 'good'}`;

  const byDevice = new Map(matrix.map(d => [d.device_id, d]));
  const alerts = [];
  for (const d of offlineTerms) alerts.push({tone: 'bad', title: d.status === 'never_seen' ? `${d.name} has not connected yet` : `${d.name} is offline`,
    detail: d.status === 'never_seen' ? `Waiting for its first connection from ${d.address}.` : `Last seen ${relTime(d.last_seen)} · ${d.address}. Punches are stored on the terminal and arrive when it reconnects.`, href: '/terminals', link: 'Check terminal'});
  for (const d of matrix) {
    if (d.recovery_status && d.recovery_status !== 'pilot_unverified') alerts.push({tone: 'warn', title: `${d.name}: event numbering needs review`, detail: 'The terminal’s event sequence restarted or rolled over. Ask IT to review before relying on new punches.', href: '/terminals', link: 'Details'});
    if (d.intake_paused_until && Date.parse(d.intake_paused_until) > Date.now()) alerts.push({tone: 'warn', title: `${d.name}: offline test running`, detail: `Punch collection is paused until ${clockFmt.format(new Date(d.intake_paused_until))}.`, href: `/offline-registrations?device=${encodeURIComponent(d.device_id)}`, link: 'Open'});
    if (!d.commands_enabled) alerts.push({tone: 'warn', title: `${d.name}: changes paused`, detail: 'Omnis can collect punches but can’t add people or capture faces on this terminal.', href: '/terminals', link: 'Turn on'});
  }
  const seen = new Set();
  for (const op of operations) {
    const key = `${op.employee_id}|${op.device_id}|${op.kind}`;
    if (seen.has(key)) continue; seen.add(key);
    const who = op.employee_name || op.employee_id, where = op.device_name || op.device_id;
    const href = `/enrolment?${params({employee: op.employee_id, device: op.device_id})}`;
    const age = (Date.now() - Date.parse(op.created_at)) / 60000;
    if (op.state === 'failed' && age < 3 * 24 * 60) alerts.push({tone: 'bad', title: `${OP_LABEL[op.kind]} failed for ${who}`, detail: `On ${where}, ${relTime(op.updated_at)}. ${opResult(op)}`, href, link: 'Open'});
    else if (op.state === 'uncertain') alerts.push({tone: 'warn', title: `Result unknown: ${OP_LABEL[op.kind].toLowerCase()} for ${who}`, detail: `On ${where}. Check the terminal; new requests to it are blocked until you clear it on the Face enrolment page.`, href, link: 'Open'});
    else if (['queued', 'sent'].includes(op.state)) {
      const device = byDevice.get(op.device_id);
      alerts.push({tone: age > 10 ? 'warn' : 'info', title: `${OP_LABEL[op.kind]} for ${who} is in progress`, detail: `${opStatus(op, isOnline(device))[0]} · ${where} · requested ${relTime(op.created_at)}`, href, link: 'Open'});
    }
  }
  if (offline.items.length) alerts.push({tone: 'warn', title: `${offline.items.length}${offline.next ? '+' : ''} user${offline.items.length === 1 ? '' : 's'} created on terminals need review`, detail: 'Link them to employees so their punches show names.', href: '/offline-registrations', link: 'Review'});
  const attention = alerts.filter(a => a.tone !== 'info').length;
  $('t-attention').textContent = attention;
  $('t-attention-sub').textContent = attention ? 'See the list below' : 'Nothing right now';
  $('t-attention-tile').className = `tile ${attention ? 'warn' : 'good'}`;
  const list = $('attention-list'); list.replaceChildren();
  if (!alerts.length) list.append(h('li', {class: 'alert ok'}, icon('check-circle'), h('div', {class: 'alert-body'}, h('strong', {}, 'All clear'), h('span', {}, 'Terminals are online and no requests need attention.'))));
  const order = {bad: 0, warn: 1, info: 2};
  for (const a of alerts.sort((x, y) => order[x.tone] - order[y.tone]).slice(0, 8))
    list.append(h('li', {class: `alert ${a.tone}`}, icon(a.tone === 'info' ? 'clock' : 'alert'), h('div', {class: 'alert-body'}, h('strong', {}, a.title), h('span', {}, a.detail)), navLink(a.link, a.href)));

  const terminals = $('overview-terminals'); terminals.replaceChildren();
  if (!matrix.length) terminals.append(h('li', {}, h('div', {class: 'tm-name'}, h('strong', {}, 'No terminals yet'), h('span', {}, 'Add your first Matrix terminal on the Terminals page.'))));
  for (const d of [...matrix].sort((a, b) => isOnline(a) - isOnline(b)))
    terminals.append(h('li', {}, h('div', {class: 'tm-name'}, h('strong', {}, d.name), h('span', {}, `${d.site} · ${d.address} · seen ${relTime(d.last_seen)}`)), statusPill(d)));

  const body = $('overview-punches'); body.replaceChildren();
  if (!recent.length) emptyRow(body, 4, 'No punches yet', 'Punches appear here as soon as a terminal sends them.');
  for (const p of recent) body.append(punchRow(p, false));
}
function personCell(p) {
  return p.omnis_employee_id
    ? h('td', {}, navLink(p.employee_name, `/employees/${encodeURIComponent(p.omnis_employee_id)}/edit`, 'row-link'), h('span', {class: 'sub'}, p.omnis_employee_id))
    : h('td', {}, h('strong', {class: 'muted'}, 'Not linked'), h('span', {class: 'sub'}, `Terminal user ${p.employee_id}`));
}
function directionCell(direction) { return h('td', {}, direction === 'IN' ? pill('In', 'ok', {plain: true}) : direction === 'OUT' ? pill('Out', 'info', {plain: true}) : pill('—', '', {plain: true})); }
function punchRow(p, details = true) {
  const row = h('tr', {}, personCell(p),
    h('td', {class: 'nowrap'}, details ? h('time', {datetime: p.occurred_at, title: stampSec(p.occurred_at)}, `${dateFmt.format(new Date(p.occurred_at))}, ${clockSecFmt.format(new Date(p.occurred_at))}`) : timeCell(p.occurred_at)),
    directionCell(p.direction),
    h('td', {}, p.device_name || p.device_id, h('span', {class: 'sub'}, p.site)));
  if (!details) return row;
  const info = `Event ${p.event_id} · terminal user ${p.employee_id} · received ${stampSec(p.received_at)} · ${p.source === 'simulator' ? 'simulator' : 'Matrix terminal'} ${p.device_id}`;
  row.append(h('td', {}, h('button', {type: 'button', class: 'info-dot', title: info, 'aria-label': `Details: ${info}`, onclick: () => toast(info, 'ok', 8000)}, icon('info'))));
  // Time first on the history page.
  row.insertBefore(row.children[1], row.children[0]);
  return row;
}

// ================================================================ EMPLOYEES
let employeeNext = null, employeeTimer = null, employeeRequest = 0;
// Column filters work like a spreadsheet's: tick the values to keep. An empty list means "all".
const employeeFilters = {groups: [], contractors: [], sites: [], terminals: [], status: []};
let employeeFilterOptions = {contractors: [], sites: []};
const EMPLOYEE_FILTER_CHOICES = {
  groups: () => [['worker', 'Worker'], ['staff', 'Staff'], ['none', 'Not set']],
  contractors: () => [['', '(No contractor)'], ...employeeFilterOptions.contractors.map(name => [name, name])],
  sites: () => employeeFilterOptions.sites.map(name => [name, name]),
  terminals: () => [['none', 'Not set up'], ['face', 'Face registered'], ['pending', 'On a terminal, no face yet']],
  status: () => [['active', 'Active'], ['inactive', 'Inactive']],
};
function employeeFiltersActive() { return Object.values(employeeFilters).some(values => values.length); }
function employeeQuery(extra = {}) {
  const query = new URLSearchParams(), search = $('employee-search-text').value.trim();
  if (search) query.set('search', search);
  for (const [key, values] of Object.entries(employeeFilters)) for (const value of values) query.append(key, value);
  for (const [key, value] of Object.entries(extra)) if (value !== '' && value !== null && value !== undefined) query.set(key, value);
  return query.toString();
}
function markEmployeeFilters() {
  for (const button of document.querySelectorAll('.th-filter')) {
    const on = employeeFilters[button.dataset.key].length > 0;
    button.classList.toggle('on', on); button.title = on ? 'Filtered. Click to change.' : 'Filter this column';
  }
  $('employee-filters-clear').hidden = !employeeFiltersActive();
}
let filterPop = null;
function closeFilterPop() { if (filterPop) { filterPop.remove(); filterPop = null; } }
function openFilterPop(button) {
  const key = button.dataset.key, already = filterPop?.dataset.key === key;
  closeFilterPop();
  if (already) return;
  const choices = EMPLOYEE_FILTER_CHOICES[key](), current = employeeFilters[key];
  const boxes = choices.map(([value, label]) => h('label', {class: 'check', 'data-label': label.toLowerCase()},
    h('input', {type: 'checkbox', value, checked: !current.length || current.includes(value)}), label));
  const inputs = boxes.map(box => box.querySelector('input'));
  const all = h('input', {type: 'checkbox'}), apply = h('button', {type: 'button', class: 'btn primary small'}, 'Apply');
  const shown = () => boxes.filter(box => !box.hidden).map(box => box.querySelector('input'));
  const sync = () => {
    const visible = shown(), ticked = visible.filter(input => input.checked).length;
    all.checked = visible.length > 0 && ticked === visible.length; all.indeterminate = ticked > 0 && ticked < visible.length;
    apply.disabled = !inputs.some(input => input.checked);
  };
  all.addEventListener('change', () => { for (const input of shown()) input.checked = all.checked; sync(); });
  for (const input of inputs) input.addEventListener('change', sync);
  const find = h('input', {type: 'search', class: 'filter-find', placeholder: 'Search values', 'aria-label': 'Search values', hidden: choices.length < 9});
  find.addEventListener('input', () => {
    const text = find.value.trim().toLowerCase();
    for (const box of boxes) box.hidden = !!text && !box.dataset.label.includes(text);
    sync();
  });
  const done = values => { employeeFilters[key] = values; closeFilterPop(); markEmployeeFilters(); loadEmployees().catch(fail); };
  apply.addEventListener('click', () => {
    // When values are hidden by the search box, only the visible ticked ones are kept (as in Excel).
    const pool = find.value.trim() ? shown() : inputs, ticked = pool.filter(input => input.checked).map(input => input.value);
    done(ticked.length === choices.length ? [] : ticked);
  });
  filterPop = h('div', {class: 'filter-pop', role: 'dialog', 'aria-label': `Filter ${button.dataset.label}`, 'data-key': key},
    find, choices.length ? h('label', {class: 'check filter-all'}, all, '(Select all)') : h('p', {class: 'muted'}, 'Nothing to filter by yet.'),
    h('div', {class: 'filter-list'}, boxes),
    h('div', {class: 'btn-row'}, apply, h('button', {type: 'button', class: 'btn small ghost', onclick: () => done([])}, 'Clear filter')));
  document.body.append(filterPop); sync();
  const at = button.getBoundingClientRect(), width = filterPop.offsetWidth, height = filterPop.offsetHeight;
  filterPop.style.left = `${Math.max(8, Math.min(at.left, window.innerWidth - width - 8))}px`;
  filterPop.style.top = `${at.bottom + 6 + height > window.innerHeight ? Math.max(8, at.top - height - 6) : at.bottom + 6}px`;
  (find.hidden ? all : find).focus();
}
for (const cell of document.querySelectorAll('[data-page="employees"] th[data-filter]')) {
  const label = cell.textContent.trim();
  const button = h('button', {type: 'button', class: 'th-filter', 'data-key': cell.dataset.filter, 'data-label': label,
    'aria-label': `Filter ${label}`, 'aria-haspopup': 'dialog', title: 'Filter this column'}, icon('filter'));
  button.addEventListener('click', event => { event.stopPropagation(); openFilterPop(button); });
  cell.append(button);
}
document.addEventListener('mousedown', event => { if (filterPop && !filterPop.contains(event.target) && !event.target.closest('.th-filter')) closeFilterPop(); });
document.addEventListener('keydown', event => { if (event.key === 'Escape' && filterPop) closeFilterPop(); });
window.addEventListener('resize', closeFilterPop);
document.addEventListener('scroll', event => { if (filterPop && !filterPop.contains(event.target)) closeFilterPop(); }, true);
async function loadEmployeeFilterOptions() {
  try {
    const options = await get('/api/employees/filter-options');
    employeeFilterOptions = options;
    // A value that no longer exists (renamed site, last person removed) must not keep filtering silently.
    const before = employeeQuery();
    employeeFilters.contractors = employeeFilters.contractors.filter(name => name === '' || options.contractors.includes(name));
    employeeFilters.sites = employeeFilters.sites.filter(name => options.sites.includes(name));
    if (before !== employeeQuery()) { markEmployeeFilters(); loadEmployees().catch(fail); }
  } catch { /* the list itself reports problems */ }
}
async function loadEmployees(append = false) {
  const generation = navigation, mine = ++employeeRequest, search = $('employee-search-text').value.trim();
  const filtered = employeeFiltersActive();
  markEmployeeFilters();
  if (!append) { closeFilterPop(); void loadEmployeeFilterOptions(); }
  const data = await get(`/api/employees?${employeeQuery({limit: 100, after: append ? employeeNext : ''})}`);
  if (generation !== navigation || mine !== employeeRequest) return;
  const body = $('employees');
  if (!append) body.replaceChildren();
  if (!data.items.length && !append) {
    if (search || filtered) emptyRow(body, 8, search ? `No one matches “${search}”` : 'No one matches these filters', 'Check the spelling, or change or clear the filters.');
    else emptyRow(body, 8, 'No employees yet', 'Add your first employee to get started. ', navLink('Add employee', '/employees/new', 'btn primary small'));
  }
  for (const e of data.items) body.append(employeeRow(e));
  syncSelection();
  employeeNext = data.next; $('more-employees').hidden = !employeeNext;
  const count = body.querySelectorAll('tr[data-href]').length;
  $('employee-count').textContent = count ? `${count}${employeeNext ? '+' : ''} ${search || filtered ? 'matching' : ''} employee${count === 1 ? '' : 's'}`.replace('  ', ' ') : '';
  $('export-employees').disabled = !count;
}
busyButton($('export-employees'), async () => {
  await download(`/api/employees/export.xlsx?${employeeQuery()}`, `omnis-employees-${new Date().toISOString().slice(0, 10)}.xlsx`, 120000);
  toast('Employee list downloaded.');
});
function terminalChips(terminals) {
  if (!terminals?.length) return h('span', {class: 'muted'}, 'Not set up');
  return h('div', {class: 'chips'}, terminals.map(t => {
    if (t.enrolled.includes('face')) return h('span', {class: 'chip ok', title: `Face captured on ${t.device_name}`}, icon('check'), `Face · ${t.device_name}`);
    const [word, tone] = SYNC_WORDS[t.sync_state] || [t.sync_state, ''];
    return h('span', {class: `chip ${tone === 'ok' ? '' : tone === 'bad' ? 'warn' : tone}`, title: `${t.device_name}: ${word}`}, `${t.device_name} · ${word.toLowerCase()}`);
  }));
}
const GROUP_WORDS = {worker: 'Worker', staff: 'Staff'};
function employeeRow(e) {
  const href = `/employees/${encodeURIComponent(e.id)}/edit`;
  const action = e.terminals?.length || !can('enrolment.run') ? h('span', {class: 'chev'}, icon('chevron-right'))
    : navLink('Set up', `/enrolment?${params({employee: e.id})}`, 'btn small');
  return h('tr', {'data-href': href},
    h('td', {class: 'sel-col', hidden: !can('employees.delete')}, h('input', {type: 'checkbox', class: 'emp-select', value: e.id, 'data-name': e.name,
      'aria-label': `Select ${e.name}`, checked: selectedEmployees.has(e.id), onchange: event => toggleEmployee(e, event.target.checked)})),
    h('td', {}, navLink(e.name, href, 'row-link'), h('span', {class: 'sub'}, e.id)),
    h('td', {}, e.employee_group ? h('span', {class: `group-tag ${e.employee_group}`}, GROUP_WORDS[e.employee_group] || e.employee_group) : h('span', {class: 'muted'}, 'Not set')),
    h('td', {}, e.contractor_name || h('span', {class: 'muted'}, '—')),
    h('td', {}, (e.sites && e.sites.length ? e.sites : [e.site]).join(', ')),
    h('td', {}, terminalChips(e.terminals)),
    h('td', {}, e.active ? pill('Active', 'ok') : pill('Inactive')),
    h('td', {class: 'num'}, action));
}
$('employees').addEventListener('click', event => {
  if (event.target.closest('a,button,input,.sel-col')) return;
  const row = event.target.closest('tr[data-href]'); if (row) navigate(row.dataset.href);
});
$('employee-search-text').addEventListener('input', () => { clearTimeout(employeeTimer); employeeTimer = setTimeout(() => loadEmployees().catch(fail), 250); });
$('employee-search-text').addEventListener('keydown', event => { if (event.key === 'Enter') { event.preventDefault(); clearTimeout(employeeTimer); loadEmployees().catch(fail); } });
busyButton($('more-employees'), () => loadEmployees(true));
$('employee-filters-clear').addEventListener('click', () => { for (const key of Object.keys(employeeFilters)) employeeFilters[key] = []; loadEmployees().catch(fail); });

// ================================================================ EMPLOYEE EDITOR
let employeeVersion = null, editorDirty = false, profileCopyRunning = false;
const field = name => $('employee-form').elements.namedItem(name);
function editorError(text = '', conflict = false) { $('editor-error-text').textContent = text; $('editor-error').hidden = !text; $('reload-employee').hidden = !conflict; }
function fillEmployee(e) {
  field('id').value = e.id || ''; field('name').value = e.name || '';
  employeeSiteOrder = e.sites ? [...e.sites] : e.site ? [e.site] : [];
  renderEmployeeSites();
  for (const radio of $('employee-form').querySelectorAll('input[name=employee_group]')) radio.checked = radio.value === (e.employee_group || '');
  fillContractorSelect(field('contractor_name'), e.contractor_name || '', 'No contractor (company employee)'); field('active').checked = e.active !== 0 && e.active !== false;
  employeeVersion = e.version ?? null; $('employee-id').readOnly = employeeVersion !== null; editorDirty = false;
  const editable = can('employees.edit');
  for (const el of $('employee-form').elements) if (el.id !== 'employee-id') el.disabled = !editable && el.tagName !== 'A';
  $('save-employee').hidden = !editable;
}
$('employee-form').addEventListener('input', () => { editorDirty = true; });
async function loadEditor(first) {
  const generation = navigation, id = current.id;
  void loadSiteOptions();
  if (!first) { if (id) await loadProfileAssignments(id, generation); return; }
  $('employee-form').reset(); editorError(); $('save-employee').disabled = true;
  $('profile-assignment-panel').hidden = true; $('profile-face-panel').hidden = true; $('profile-library-panel').hidden = true; $('employee-delete-panel').hidden = true;
  if (!id) {
    fillEmployee({active: true}); $('employee-editor-title').textContent = 'New employee';
    $('editor-status').textContent = 'All fields except contractor are required.';
    $('save-employee').textContent = 'Create employee'; $('save-employee').disabled = false;
    setTimeout(() => $('employee-id').focus(), 0);
    return;
  }
  $('editor-status').textContent = 'Loading…';
  try {
    const employee = await get(`/api/employees/${encodeURIComponent(id)}`);
    if (generation !== navigation) return;
    fillEmployee(employee);
    $('page-title').textContent = employee.name; document.title = `${employee.name} · Omnis`;
    $('page-subtitle').textContent = `Employee ${employee.id}${employee.employee_group ? ` · ${GROUP_WORDS[employee.employee_group]}` : ''}${employee.contractor_name ? ` · ${employee.contractor_name}` : ''} · ${(employee.sites || [employee.site]).join(', ')}`;
    $('employee-editor-title').textContent = 'Profile'; $('editor-status').textContent = `Last changed ${relTime(employee.updated_at)}`;
    $('save-employee').textContent = 'Save changes'; $('save-employee').disabled = false;
    $('employee-enrol-link').href = `/enrolment?${params({employee: id})}`;
    $('employee-delete-panel').hidden = !can('employees.delete');
    await loadProfileAssignments(id, generation);
  } catch (error) {
    if (generation !== navigation) return;
    editorError(error.status === 404 ? 'This employee doesn’t exist. It may have been typed incorrectly.' : error.message);
    $('editor-status').textContent = 'Profile could not be loaded.';
  }
}
async function loadProfileAssignments(id, generation = navigation) {
  const [rows, operations, copies] = await Promise.all([get(`/api/assignments?${params({employee_id: id})}`), get(`/api/operations?${params({employee_id: id})}`),
    get(`/api/face-copies?${params({employee_id: id})}`).catch(() => [])]);
  const library = can('faces.copy') ? await get(`/api/face-library?${params({employee_id: id})}`).catch(() => []) : [];
  if (generation !== navigation) return;
  const list = $('profile-assignments'); list.replaceChildren(); $('profile-assignment-panel').hidden = false;
  if (!rows.length) list.append(h('li', {}, h('div', {class: 'al-name'}, h('strong', {}, 'Not on any terminal yet'), h('span', {}, 'Set the person up on a terminal so they can punch with their face.'))));
  for (const a of rows) {
    const [word, tone] = SYNC_WORDS[a.sync_state] || [a.sync_state, ''];
    list.append(h('li', {}, h('div', {class: 'al-name'}, h('strong', {}, a.device_name), h('span', {}, `Terminal user ${a.terminal_user_id} · reference ${a.reference_id}`)),
      pill(word, tone), can('enrolment.run') ? navLink('Open', `/enrolment?${params({employee: id, device: a.device_id})}`, 'btn small') : null));
  }
  renderProfileFace(id, rows, operations, copies, library);
  renderProfileLibrary(id, library);
  $('employee-enrol-link').classList.toggle('primary', !rows.length);
  $('employee-enrol-link').lastChild.textContent = rows.length ? 'Set up on another terminal' : 'Set up on a terminal';
}
// Face status per assigned terminal, from Omnis capture commands (operations are newest first).
function faceStatus(assignment, operations) {
  const ops = operations.filter(o => o.device_id === assignment.device_id && ['enroll_face', 'face_write', 'face_delete'].includes(o.kind));
  const done = ops.find(o => o.state === 'succeeded'), latest = ops[0];
  if (latest && ['queued', 'sent'].includes(latest.state)) return {word: latest.kind === 'face_delete' ? 'Removing…' : 'Capturing…', tone: 'info', op: latest};
  if (latest?.state === 'uncertain') return {word: 'Result unclear', tone: 'warn', op: latest, note: 'The terminal did not confirm the result. Check it on the Face enrolment page.'};
  if (done?.kind === 'face_delete') return {word: 'Not registered', tone: 'warn', op: done, removed: true};
  if (done) return {word: 'Registered', tone: 'ok', op: done, registered: true,
    note: latest?.kind === 'face_delete' && latest.state === 'failed' ? 'The last removal failed; the face is still on the terminal.' : null};
  if (latest?.state === 'failed') return {word: 'Last capture failed', tone: 'bad', op: latest};
  if (assignment.sync_state !== 'succeeded') return {word: 'Not registered', tone: '', note: 'Add the person to this terminal first, then capture the face.'};
  return {word: 'Not registered', tone: 'warn'};
}
function renderProfileLibrary(id, library) {
  if (!can('faces.copy')) return;
  const list = $('profile-library'); list.replaceChildren(); $('profile-library-panel').hidden = false;
  $('profile-library-summary').textContent = library.length ? `${library.length} photo${library.length === 1 ? '' : 's'} stored` : 'None yet. A face is stored the first time it is copied.';
  for (const photo of library) {
    const remove = busyButton(h('button', {type: 'button', class: 'btn small ghost', 'aria-label': 'Delete this stored photo'}, icon('trash')), async () => {
      if (!window.confirm('Delete this stored face photo from Omnis? Terminals keep the faces they already have.')) return;
      await send(`/api/face-library/${encodeURIComponent(photo.id)}?${params({employee_id: id})}`, undefined, 'DELETE');
      toast('Stored photo deleted.'); await loadProfileAssignments(id);
    });
    list.append(h('li', {}, h('div', {class: 'al-name'}, h('strong', {}, `From ${photo.source_name || photo.source_device}`),
      h('span', {title: stampSec(photo.captured_at)}, `Stored ${relTime(photo.captured_at)} · ${Math.round(photo.size / 1024)} KB`)), remove));
  }
  const erase = $('profile-library-erase'); erase.hidden = !library.length;
  erase.onclick = async () => {
    if (!window.confirm(`Erase all ${library.length} stored face photo(s) for this person from Omnis? Terminals keep the faces they already have.`)) return;
    erase.disabled = true;
    try { const r = await send(`/api/face-library?${params({employee_id: id})}`, undefined, 'DELETE'); toast(`${r.deleted} stored photo(s) erased.`); await loadProfileAssignments(id); }
    catch (error) { fail(error); } finally { erase.disabled = false; }
  };
}
function renderProfileFace(id, rows, operations, copies = [], library = []) {
  const list = $('profile-face'); list.replaceChildren(); $('profile-face-panel').hidden = false;
  const statuses = rows.map(a => [a, faceStatus(a, operations)]), count = statuses.filter(([, s]) => s.registered).length;
  $('profile-face-pill').replaceChildren(count ? pill('Face registered', 'ok', {big: true}) : pill('No face registered', 'warn', {big: true}));
  $('profile-face-summary').textContent = !rows.length ? 'Not set up on any terminal yet.'
    : `Registered on ${count} of ${rows.length} terminal${rows.length === 1 ? '' : 's'}.`;
  if (!rows.length) {
    list.append(h('li', {}, h('div', {class: 'al-name'}, h('strong', {}, 'No face captured yet'), h('span', {}, 'Set the person up on a terminal, then capture their face there.')),
      can('enrolment.run') ? navLink('Set up', `/enrolment?${params({employee: id})}`, 'btn small primary') : null));
    return;
  }
  const sources = statuses.filter(([, s]) => s.registered).map(([a]) => a);
  const running = copies.find(c => ['reading', 'writing'].includes(c.state)); profileCopyRunning = !!running;
  for (const [a, s] of statuses) {
    const copied = s.op?.kind === 'face_write';
    const when = s.op ? h('span', {class: 'face-when', title: stampSec(s.op.updated_at)},
      `${s.removed ? 'Removed' : s.registered ? (copied ? 'Copied' : 'Captured') : s.tone === 'bad' ? 'Tried' : 'Started'} ${relTime(s.op.updated_at)}`) : null;
    const copy = copies.find(c => c.target_device === a.device_id);
    let copyNote = null, copyButton = null;
    if (copy && ['reading', 'writing'].includes(copy.state)) copyNote = h('span', {}, `Copying face from ${copy.source_name}… (${copy.state === 'reading' ? 'reading' : 'sending to this terminal'})`);
    else if (copy?.state === 'failed' && !s.registered) copyNote = h('span', {class: 'face-fail'}, `Copy from ${copy.source_name} failed: ${copy.result}`);
    if (!s.registered && library.length && a.sync_state === 'succeeded' && !running && can('faces.copy')) {
      copyButton = h('button', {type: 'button', class: 'btn small primary', title: 'Send the face photo stored in Omnis to this terminal'}, icon('face'), 'Send stored face');
      busyButton(copyButton, async () => {
        await send('/api/face-copies', {employee_id: id, target_device_id: a.device_id, use_library: true});
        toast(`Sending the stored face to ${a.device_name}. This takes a few seconds while the terminal is online.`);
        await loadProfileAssignments(id);
      });
    }
    if (!s.registered && sources.length && a.sync_state === 'succeeded' && !running && can('faces.copy')) {
      const source = sources[0];
      copyButton = h('button', {type: 'button', class: 'btn small primary', title: `Copy the face already captured on ${source.device_name} — no need to capture again`},
        icon('face'), `Copy face from ${source.device_name}`);
      busyButton(copyButton, async () => {
        await send('/api/face-copies', {employee_id: id, source_device_id: source.device_id, target_device_id: a.device_id});
        toast(`Copying the face from ${source.device_name} to ${a.device_name}. This takes a few seconds while both terminals are online.`);
        await loadProfileAssignments(id);
      });
    }
    const removeButton = s.registered && !running && can('faces.copy') ? busyButton(h('button', {type: 'button', class: 'btn small ghost',
      title: `Delete this person’s face from ${a.device_name}. Other terminals and the stored photo are not affected.`}, icon('trash'), 'Remove face'), async () => {
      if (!window.confirm(`Remove ${field('name').value || id}’s face from ${a.device_name}? They will not be recognised there until a face is captured or copied again.`)) return;
      const r = await send('/api/face-removals', {employee_id: id, device_id: a.device_id});
      toast(r.state === 'succeeded' ? `Face removed from ${a.device_name}.` : `Removing the face from ${a.device_name}. This takes a few seconds while the terminal is online.`);
      await loadProfileAssignments(id);
    }) : null;
    const action = !can('enrolment.run') ? null : s.registered ? navLink('Recapture', `/enrolment?${params({employee: id, device: a.device_id})}`, 'btn small ghost')
      : navLink('Capture face', `/enrolment?${params({employee: id, device: a.device_id})}`, copyButton ? 'btn small' : 'btn small primary');
    list.append(h('li', {}, h('div', {class: 'al-name'}, h('strong', {}, a.device_name), when, s.note ? h('span', {}, s.note) : null, copyNote),
      s.registered ? h('span', {class: 'chip ok'}, icon('check'), copied ? 'Registered · copied' : 'Registered') : pill(copyNote && running ? 'Copying…' : s.word, copyNote && running ? 'info' : s.tone),
      s.tone === 'info' ? null : copyButton, s.tone === 'info' ? null : action, s.tone === 'info' ? null : removeButton));
  }
}
$('employee-form').addEventListener('submit', async event => {
  event.preventDefault();
  const form = $('employee-form');
  if (!form.reportValidity()) return;
  const generation = navigation, id = current.id; editorError(); $('save-employee').disabled = true;
  const sites = employeeSiteOrder.filter(site => siteList.some(s => s.name === site) || site);
  if (!sites.length) { editorError('Tick at least one site.'); $('save-employee').disabled = false; return; }
  const group = $('employee-form').querySelector('input[name=employee_group]:checked')?.value || '';
  const data = {id: field('id').value.trim(), name: field('name').value.trim(), sites, site: sites[0], employee_group: group, contractor_name: field('contractor_name').value, active: field('active').checked};
  if (id) data.version = employeeVersion;
  try {
    const saved = await send(id ? `/api/employees/${encodeURIComponent(id)}` : '/api/employees', data, id ? 'PUT' : 'POST');
    if (generation !== navigation) return;
    if (!id) { toast(`${saved.name} was added. Next: set them up on a terminal.`); navigate(`/employees/${encodeURIComponent(saved.id)}/edit`); return; }
    fillEmployee(saved); $('page-title').textContent = saved.name;
    $('editor-status').textContent = 'Saved just now';
    const needsSync = await get(`/api/assignments?${params({employee_id: id})}`).then(rows => rows.some(r => r.sync_state === 'stale')).catch(() => false);
    toast(needsSync ? 'Saved. The name or status changed — open each terminal below and choose “Update terminal”.' : 'Changes saved.');
    await loadProfileAssignments(id, generation);
  } catch (error) {
    if (generation !== navigation) return;
    if (error.status === 409 && id) editorError('Someone else changed this profile while you were editing. Load the latest version, then make your change again.', true);
    else if (error.status === 409) editorError(`Employee ID ${data.id} already exists. Choose a different ID or open the existing profile.`);
    else editorError(error.message);
  } finally { if (generation === navigation) $('save-employee').disabled = false; }
});
$('reload-employee').addEventListener('click', () => void refresh(true));

// ================================================================ TERMINALS
async function loadTerminals() {
  const generation = navigation;
  if (can('system.manage')) void loadSiteOptions();
  const data = await terminalsData();
  if (generation !== navigation) return;
  const cards = $('terminal-cards'); cards.replaceChildren();
  if (!data.matrix.length) cards.append(h('section', {class: 'card'}, h('h2', {}, 'No terminals yet'),
    h('p', {class: 'muted'}, 'Register your first Matrix terminal. You’ll need its IP address, Ethernet MAC address and firmware version.'),
    can('terminals.manage') ? h('div', {class: 'btn-row'}, h('button', {type: 'button', class: 'btn primary', onclick: openMatrixDialog}, icon('plus'), 'Add Matrix terminal')) : null));
  for (const d of data.matrix) cards.append(terminalCard(d));
  const unknown = await get('/api/matrix/auth-rejections').then(r => r.unknown_terminal).catch(() => null);
  if (generation !== navigation) return;
  $('terminal-notices').replaceChildren();
  if (unknown) $('terminal-notices').append(h('div', {class: 'banner warn', role: 'status'}, h('strong', {}, `Rejected connection attempts from unknown terminals in the last ${unknown.hours} h: at least ${unknown.count}`),
    `Last ${relTime(unknown.last_at)} from ${unknown.last_source}. These used a terminal ID Omnis does not know. Repeated failures are blocked automatically.`));
  const body = $('devices'); body.replaceChildren();
  if (!data.simulators.length) emptyRow(body, 5, 'No simulators', 'Simulators are only used for testing.');
  for (const d of data.simulators) body.append(h('tr', {}, h('td', {}, d.name, h('span', {class: 'sub'}, d.id)), h('td', {}, d.site), h('td', {}, statusPill(d)), h('td', {}, timeCell(d.last_seen)), h('td', {}, timeCell(d.last_punch))));
}
function terminalCard(d) {
  const manage = can('terminals.manage');
  const toggle = h('button', {type: 'button', class: 'switch', role: 'switch', 'aria-checked': String(!!d.commands_enabled), 'aria-label': `Allow Omnis to send changes to ${d.name}`, disabled: !manage, title: manage ? null : 'Only Terminal Managers and Owners can change this'});
  toggle.addEventListener('click', async () => {
    const enabled = !d.commands_enabled; toggle.disabled = true;
    try {
      await send(`/api/matrix/devices/${encodeURIComponent(d.device_id)}/commands`, {enabled}, 'PUT');
      d.commands_enabled = enabled; toggle.setAttribute('aria-checked', String(enabled));
      toast(enabled ? `${d.name} can now receive people and face-capture requests.` : `Changes paused for ${d.name}. Punches are still collected.`);
    } catch (error) { fail(error); } finally { toggle.disabled = false; }
  });
  const banners = [];
  if (d.status === 'never_seen') banners.push(h('div', {class: 'banner warn'}, h('strong', {}, 'Waiting for the first connection'), d.connection_mode === 'internet' ? 'Enter the remote-site server settings (omnis.parason.io, port 443, HTTPS on) on the terminal.' : 'Enter the office server settings on the terminal. It may use any IP address on the office network.'));
  else if (!isOnline(d)) banners.push(h('div', {class: 'banner error'}, h('strong', {}, `Offline since ${relTime(d.last_seen)}`), d.connection_mode === 'internet' ? 'Check power and the site’s internet connection.' : 'Check power and network cable.'));
  if (d.intake_paused_until && Date.parse(d.intake_paused_until) > Date.now()) banners.push(h('div', {class: 'banner warn'}, h('strong', {}, 'Offline test running'), `Punch collection resumes automatically at ${clockFmt.format(new Date(d.intake_paused_until))}.`));
  if (d.recovery_status && d.recovery_status !== 'pilot_unverified') banners.push(h('div', {class: 'banner warn'}, h('strong', {}, 'Event numbering needs review'), 'The terminal restarted or rolled over its event sequence. Ask IT to review before relying on new punches.'));
  if (d.previous_address && d.address_changed_at && Date.now() - Date.parse(d.address_changed_at) < 7 * 86400000) banners.push(h('div', {class: 'banner info'},
    `IP changed from ${d.previous_address} to ${d.address} ${relTime(d.address_changed_at)} — updated automatically.`));
  const rejected = d.rejected_attempts;
  if (rejected) banners.push(h('div', {class: 'banner warn'}, h('strong', {}, `Rejected connection attempts in the last ${rejected.hours} h: at least ${rejected.count}`),
    `Last ${relTime(rejected.last_at)} from ${rejected.last_source}: ${REJECT_WORDS[rejected.last_reason] || 'rejected'}. If this is the terminal itself, check its server settings; otherwise someone may be guessing. Repeated failures are blocked automatically.`));
  const web = terminalUrl(d.address);
  return h('section', {class: 'card terminal-card', 'aria-label': d.name},
    h('div', {class: 'tc-head'}, h('div', {}, h('h2', {}, d.name), h('p', {}, `${d.site} · ${d.face_supported ? 'Face + card' : 'Fingerprint + card'}`)),
      h('div', {class: 'tc-status'}, statusPill(d, true), h('small', {}, d.last_seen ? `Last seen ${relTime(d.last_seen)}` : 'Never connected'),
        manage ? h('button', {type: 'button', class: 'btn small', 'aria-label': `Edit ${d.name}`, onclick: () => openEditTerminal(d)}, icon('pencil'), 'Edit') : null)),
    banners,
    h('dl', {class: 'details'},
      ...ipRows(d, web),
      h('dt', {}, 'Model'), h('dd', {}, `${d.model} · firmware ${d.firmware}`),
      h('dt', {}, 'MAC address'), h('dd', {class: 'mono'}, formatMac(d.serial_no)),
      h('dt', {}, 'Factory serial'), h('dd', {}, d.factory_serial ? h('span', {class: 'mono'}, d.factory_serial) : h('span', {class: 'muted'}, 'Not entered')),
      h('dt', {}, 'Latest punch'), h('dd', {}, d.last_punch ? timeCell(d.last_punch) : 'None yet'),
      h('dt', {}, 'Connection'), h('dd', {}, CONNECTION_WORDS[d.connection_mode] || d.connection_mode),
      h('dt', {}, 'Omnis ID'), h('dd', {class: 'mono'}, d.device_id)),
    h('div', {class: 'switch-row'}, h('div', {class: 'sw-text'}, h('strong', {}, 'Allow Omnis to send changes'),
      h('span', {}, 'Needed to add people and start face capture from Omnis. When off, the terminal only sends punches.')), toggle),
    faceAccessRow(d, manage),
    h('div', {class: 'tc-links'}, can('enrolment.run') ? navLink('Enrol someone here', `/enrolment?${params({device: d.device_id})}`, 'btn small') : null,
      can('offline.import') ? navLink('Users created on this terminal', `/offline-registrations?${params({device: d.device_id})}`, 'btn small ghost') : null));
}
// In internet mode Omnis only sees the site's public address, so the web admin link needs the office IP.
function ipRows(d, web) {
  const link = address => h('a', {href: terminalUrl(address), target: '_blank', rel: 'noopener noreferrer'}, 'Open web admin ', icon('external'));
  if (d.connection_mode !== 'internet') return [h('dt', {}, 'IP address'), h('dd', {}, h('span', {class: 'mono'}, d.address), ' · ', link(d.address))];
  return [h('dt', {}, 'Public address'), h('dd', {}, h('span', {class: 'mono'}, d.address), h('span', {class: 'muted'}, ' (the site’s internet address)')),
    h('dt', {}, 'Office IP'), h('dd', {}, d.device_api_address ? [h('span', {class: 'mono'}, d.device_api_address), ' · ', link(d.device_api_address)]
      : h('span', {class: 'muted'}, 'Unknown — open the web admin from a computer on the terminal’s own network'))];
}
// How Omnis can copy faces to/from this terminal.
function faceAccessRow(d, manage) {
  if (!d.face_supported) return null;
  const model = /FACE200T/i.test(d.model) ? 'face200t' : 'facee';
  const text = d.device_api_address
    ? `Direct: Omnis reads and writes face photos at ${d.device_api_address}.`
    : model === 'face200t' ? 'Over the internet: can receive copied faces. To copy faces *from* this model, set up direct access.'
    : 'Over the internet: can send and receive copied faces.';
  const button = !manage ? null : h('button', {type: 'button', class: 'btn small ghost', onclick: () => openDeviceApi(d)}, d.device_api_address ? 'Change' : 'Set up direct access');
  const remove = manage && d.device_api_address ? busyButton(h('button', {type: 'button', class: 'btn small ghost'}, 'Remove'), async () => {
    if (!window.confirm(`Remove direct access to ${d.name}? Face copies will use the internet route instead.`)) return;
    await send(`/api/matrix/devices/${encodeURIComponent(d.device_id)}/device-api`, undefined, 'DELETE');
    toast(`Direct access to ${d.name} removed.`); await loadTerminals();
  }) : null;
  return h('div', {class: 'switch-row'}, h('div', {class: 'sw-text'}, h('strong', {}, 'Face copy'), h('span', {}, text.replace(/\*/g, ''))), h('div', {class: 'tc-links'}, button, remove));
}
let deviceApiTerminal = null;
function openDeviceApi(d) {
  deviceApiTerminal = d; const form = $('device-api-form'); form.reset();
  $('device-api-title').textContent = `Direct access · ${d.name}`;
  form.elements.namedItem('address').value = d.device_api_address || (d.connection_mode === 'internet' ? '' : d.address);
  $('device-api-error').hidden = true; openDialog($('device-api-dialog')); $('da-address').focus();
}
$('device-api-form').addEventListener('submit', async event => {
  event.preventDefault(); if (!deviceApiTerminal) return;
  const form = event.target, data = Object.fromEntries(['address', 'username', 'password'].map(n => [n, n === 'password' ? form.elements.namedItem(n).value : form.elements.namedItem(n).value.trim()]));
  $('device-api-save').disabled = true; $('device-api-error').hidden = true;
  try {
    await send(`/api/matrix/devices/${encodeURIComponent(deviceApiTerminal.device_id)}/device-api`, data, 'PUT');
    form.reset(); $('device-api-dialog').close(); toast(`Direct access saved for ${deviceApiTerminal.name}.`); await loadTerminals();
  } catch (error) { $('device-api-error').textContent = error.message; $('device-api-error').hidden = false; }
  finally { $('device-api-save').disabled = false; }
});
// Edit Matrix terminal dialog
let editingTerminal = null;
function openEditTerminal(d) {
  editingTerminal = d;
  const form = $('edit-terminal-form'); form.reset();
  $('edit-terminal-title').textContent = `Edit ${d.name}`;
  void loadSiteOptions().then(() => setSite(form.elements.namedItem('site'), d.site));
  for (const [name, value] of Object.entries({name: d.name, factory_serial: d.factory_serial || '', serial_no: formatMac(d.serial_no), model: d.model, firmware: d.firmware}))
    form.elements.namedItem(name).value = value;
  setSite(form.elements.namedItem('site'), d.site);
  $('et-mac-warning').hidden = true; $('edit-terminal-error').hidden = true;
  openDialog($('edit-terminal-dialog')); $('et-name').focus();
}
const macDigits = value => value.replace(/[:\-. ]/g, '').toUpperCase();
$('et-serial').addEventListener('input', () => { $('et-mac-warning').hidden = !editingTerminal || macDigits($('et-serial').value) === editingTerminal.serial_no; });
$('edit-terminal-form').addEventListener('submit', async event => {
  event.preventDefault(); if (!editingTerminal) return;
  const d = editingTerminal, form = event.target, data = {};
  const before = {name: d.name, site: d.site, factory_serial: d.factory_serial || '', serial_no: d.serial_no, model: d.model, firmware: d.firmware};
  for (const name of Object.keys(before)) {
    const raw = form.elements.namedItem(name).value.trim(), value = name === 'serial_no' ? macDigits(raw) : raw;
    if (value !== before[name]) data[name] = value;
  }
  if (!Object.keys(data).length) { $('edit-terminal-dialog').close(); toast('No changes to save.'); return; }
  const button = $('edit-terminal-submit'); button.disabled = true; $('edit-terminal-error').hidden = true;
  try {
    await send(`/api/matrix/devices/${encodeURIComponent(d.device_id)}`, data, 'PUT');
    $('edit-terminal-dialog').close(); toast(`Saved changes to ${data.name || d.name}.`);
    await loadTerminals();
  } catch (error) { $('edit-terminal-error').textContent = error.message; $('edit-terminal-error').hidden = false; }
  finally { button.disabled = false; }
});
// Simulator registration (testing only)
$('register-form').addEventListener('submit', async event => {
  event.preventDefault();
  try {
    const device = await send('/api/devices', Object.fromEntries(new FormData(event.target)));
    $('device-secret').replaceChildren(credentials([['Simulator ID', device.id], ['Device token', device.token]], 'Save this token now — it is shown only once.'));
    $('device-secret').hidden = false; event.target.reset(); toast('Simulator registered.'); await loadTerminals();
  } catch (error) { fail(error); }
});
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch {
    const area = h('textarea', {readOnly: true}); area.value = text; area.className = 'sr-only'; document.body.append(area); area.select();
    let ok = false; try { ok = document.execCommand('copy'); } catch { ok = false; } area.remove(); return ok;
  }
}
function copyButton(value, label) {
  const button = h('button', {type: 'button', class: 'btn small', 'aria-label': `Copy ${label}`}, icon('copy'), 'Copy');
  button.addEventListener('click', async () => {
    const ok = await copyText(value);
    button.lastChild.textContent = ok ? 'Copied' : 'Select and copy';
    setTimeout(() => { button.lastChild.textContent = 'Copy'; }, 2000);
  });
  return button;
}
function credentials(rows, warning) {
  return h('div', {class: 'creds'}, warning ? h('div', {class: 'banner warn'}, h('strong', {}, warning)) : null,
    rows.map(([k, v]) => h('div', {class: 'cred-row'}, h('span', {class: 'k'}, k), h('code', {}, v), copyButton(v, k))));
}
// Add Matrix terminal dialog
let terminalIdEdited = false, modelEdited = false;
function openMatrixDialog() {
  $('matrix-form').reset(); $('matrix-form').hidden = false; $('matrix-secret').hidden = true; $('matrix-secret').replaceChildren();
  $('matrix-error').hidden = true; terminalIdEdited = false; modelEdited = false; void loadSiteOptions();
  openDialog($('matrix-dialog')); $('mx-name').focus();
}
$('new-matrix').addEventListener('click', openMatrixDialog);
const slug = value => value.toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 70);
$('mx-name').addEventListener('input', () => { if (!terminalIdEdited) $('mx-id').value = $('mx-name').value.trim() ? `matrix-${slug($('mx-name').value)}` : ''; });
$('mx-id').addEventListener('input', () => { terminalIdEdited = true; });
$('mx-model').addEventListener('input', () => { modelEdited = true; });
for (const id of ['mx-serial', 'mx-address']) $(id).addEventListener('input', () => $(id).setCustomValidity(''));
$('mx-type').addEventListener('change', () => { if (!modelEdited) $('mx-model').value = $('mx-type').value === '8' ? 'COSEC ARGO FACEE' : 'COSEC ARGO'; });
$('matrix-form').addEventListener('submit', async event => {
  event.preventDefault();
  const error = $('matrix-error'); error.hidden = true;
  const mac = $('mx-serial').value.replace(/[^0-9a-fA-F]/g, '').toUpperCase();
  $('mx-serial').setCustomValidity(/^[0-9A-F]{12}$/.test(mac) ? '' : 'Enter the 12 hexadecimal digits of the Ethernet MAC address, e.g. 00:1B:09:11:5C:88.');
  $('mx-address').setCustomValidity(/^(\d{1,3}\.){3}\d{1,3}$/.test($('mx-address').value.trim()) ? '' : 'Enter an IPv4 address such as 192.168.5.191.');
  if (!$('mx-id').value && $('mx-name').value.trim()) $('mx-id').value = `matrix-${slug($('mx-name').value)}`;
  if (!$('matrix-form').checkValidity()) { if (!$('mx-id').checkValidity()) $('matrix-form').querySelector('details').open = true; $('matrix-form').reportValidity(); return; }
  const data = Object.fromEntries(new FormData(event.target));
  Object.assign(data, {serial_no: mac, device_type: Number(data.device_type), address: data.address.trim(), name: data.name.trim(), site: data.site.trim()});
  $('matrix-submit').disabled = true;
  try {
    const device = await send('/api/matrix/devices', data);
    if (!PUSH_SERVER) { const servers = await get('/api/matrix/push-servers'); PUSH_SERVER = servers.lan; PUSH_SERVER_REMOTE = servers.remote; }
    $('matrix-form').hidden = true;
    const settingsTable = server => h('div', {class: 'table-wrap'}, h('table', {class: 'settings-table'}, h('tbody', {},
      [['Server type', 'Third Party'], ['Server address', server.address], ['Port', server.port], ['Directory / path', server.directory],
        ['HTTPS', server === PUSH_SERVER_REMOTE ? 'On' : 'Off'], ['User ID', device.username], ['Password', 'the password above'], ['Interface', 'Manual → Ethernet']]
        .map(([k, v]) => h('tr', {}, h('td', {}, k), h('td', {}, v))))));
    $('matrix-secret').replaceChildren(h('div', {class: 'creds'},
      h('div', {class: 'banner ok'}, h('strong', {}, `${data.name} is registered.`), 'Now enter the connection settings on the terminal.'),
      credentials([['User ID', device.username], ['Password', device.token]], 'Copy the password now. It is shown only once and Omnis cannot display it again.'),
      h('h3', {}, 'Enter these on the terminal'),
      h('p', {class: 'muted'}, 'Open the terminal’s web admin, go to its server (PUSH / third-party server) settings and enter:'),
      h('h4', {}, 'In the office'),
      settingsTable(PUSH_SERVER),
      h('div', {class: 'banner info'}, 'The terminal may use any IP address on the office network. If DHCP gives it a new address, Omnis follows it automatically and shows the change on the terminal’s card.'),
      h('h4', {}, 'At a remote site (over the internet)'),
      settingsTable(PUSH_SERVER_REMOTE),
      h('p', {class: 'muted'}, 'For a remote site, also set the terminal’s connection policy to “Remote site over internet” on the Users from terminals page. HTTPS is then required and any IP is accepted.'),
      h('p', {class: 'muted'}, 'Sending changes (adding people, face capture) stays off until you turn on “Allow Omnis to send changes” on the terminal’s card after it connects.'),
      h('div', {class: 'form-actions'}, h('a', {class: 'btn', href: terminalUrl(data.address), target: '_blank', rel: 'noopener noreferrer'}, 'Open terminal web admin ', icon('external')),
        h('button', {type: 'button', class: 'btn primary', 'data-close': ''}, 'Done'))));
    $('matrix-secret').hidden = false; $('matrix-dialog').querySelector('.dialog-head button').focus();
    toast(`${data.name} registered.`); await loadTerminals();
  } catch (err) {
    error.textContent = err.status === 409 ? 'A terminal with this Omnis ID or MAC address is already registered.' : err.message; error.hidden = false;
  } finally { $('matrix-submit').disabled = false; }
});
$('matrix-dialog').addEventListener('close', () => { $('matrix-secret').replaceChildren(); $('matrix-secret').hidden = true; $('matrix-form').hidden = false; });

// ================================================================ ENROLMENT
const enrol = {employee: null, deviceId: '', terminals: [], operations: [], allOperations: [], suggestion: null, active: false, request: 0};
const enrolPicker = makePicker($('enrol-picker'), {inputId: 'enrol-employee', onChange: employee => { enrol.employee = employee; enrol.suggestion = null; enrol.chain = null; syncEnrolUrl(); void loadEnrolment(); }});
function syncEnrolUrl() { const query = params({employee: enrol.employee?.id || '', device: enrol.deviceId}).toString(); history.replaceState(null, '', '/enrolment' + (query ? '?' + query : '')); }
async function loadEnrolment(first) {
  const generation = navigation, mine = ++enrol.request;
  if (first) {
    enrol.deviceId = current.device || ''; enrol.suggestion = null;
    if (current.employee && current.employee !== enrol.employee?.id) {
      try { enrol.employee = await get(`/api/employees/${encodeURIComponent(current.employee)}`); enrolPicker.set(enrol.employee); }
      catch { enrol.employee = null; enrolPicker.set(null); toast(`Employee ${current.employee} was not found.`, 'error'); }
    } else if (!current.employee) { enrol.employee = null; enrolPicker.set(null); }
  }
  const terms = await terminalsData();
  if (generation !== navigation || mine !== enrol.request) return;
  enrol.terminals = terms.matrix;
  if (!enrol.deviceId && enrol.terminals.length === 1) enrol.deviceId = enrol.terminals[0].device_id;
  const onlineTerms = enrol.terminals.filter(isOnline);
  if (!enrol.deviceId && onlineTerms.length === 1) enrol.deviceId = onlineTerms[0].device_id;
  if (enrol.deviceId && !enrol.terminals.some(t => t.device_id === enrol.deviceId)) enrol.deviceId = '';
  const device = enrol.terminals.find(t => t.device_id === enrol.deviceId);
  const scopeAll = $('history-scope').value === 'all';
  const [deviceOps, allOps, suggestion, employee, employeeOps] = await Promise.all([
    device ? get(`/api/operations?${params({device_id: device.device_id})}`) : Promise.resolve([]),
    scopeAll || !device ? get('/api/operations') : Promise.resolve(null),
    device && enrol.employee ? get(`/api/matrix/devices/${encodeURIComponent(device.device_id)}/assignment-suggestion?${params({employee_id: enrol.employee.id})}`) : Promise.resolve(null),
    enrol.employee ? get(`/api/employees/${encodeURIComponent(enrol.employee.id)}`).catch(() => enrol.employee) : Promise.resolve(null),
    enrol.employee ? get(`/api/operations?${params({employee_id: enrol.employee.id})}`).catch(() => []) : Promise.resolve([]),
  ]);
  if (generation !== navigation || mine !== enrol.request) return;
  enrol.operations = deviceOps; enrol.suggestion = suggestion; if (employee) enrol.employee = employee; enrol.employeeOps = employeeOps;
  enrol.active = deviceOps.some(op => ['queued', 'sent'].includes(op.state)) || !!enrol.chain;
  renderTerminalChoices();
  await advanceChain(device);
  if (generation !== navigation || mine !== enrol.request) return;
  renderFlow(device);
  renderHistory(scopeAll || !device ? allOps : deviceOps.filter(op => !enrol.employee || op.employee_id === enrol.employee.id));
}
function renderTerminalChoices() {
  const box = $('enrol-terminals');
  if (!enrol.terminals.length) { box.replaceChildren(h('p', {class: 'muted'}, 'No terminals registered yet. ', navLink('Add a terminal', '/terminals'))); return; }
  const sorted = [...enrol.terminals].sort((a, b) => isOnline(b) - isOnline(a) || a.name.localeCompare(b.name));
  const select = h('select', {id: 'enrol-terminal', onchange: event => { enrol.deviceId = event.target.value; enrol.suggestion = null; enrol.chain = null; syncEnrolUrl(); void loadEnrolment(); }},
    h('option', {value: ''}, 'Choose a terminal…'),
    sorted.map(t => h('option', {value: t.device_id, selected: t.device_id === enrol.deviceId},
      `${t.name} — ${t.site} · ${isOnline(t) ? 'online' : t.status === 'never_seen' ? 'never connected' : 'offline'}${t.commands_enabled ? '' : ' · changes paused'}`)));
  const focused = document.activeElement?.id === 'enrol-terminal';
  box.replaceChildren(select);
  if (focused) select.focus();
}
function devicePending(device) { return enrol.operations.find(op => ['queued', 'sent', 'uncertain'].includes(op.state)); }
function cancelButton(op, label = 'Cancel request') {
  return busyButton(h('button', {type: 'button', class: 'btn small danger'}, label), async () => {
    await send(`/api/operations/${encodeURIComponent(op.id)}/cancel`); toast('Request cancelled.'); await loadEnrolment();
  });
}
function canResolve(op) { return op && (op.state === 'uncertain' || (op.state === 'sent' && Date.now() - Date.parse(op.updated_at) > 5 * 60000)); }
function resolveButtons(op, small = false) {
  const settle = (outcome, done) => async () => {
    await send(`/api/operations/${encodeURIComponent(op.id)}/resolve`, {outcome}); toast(done); await loadEnrolment();
  };
  const row = h('div', {class: 'btn-row'});
  if (['user_sync', 'enroll_face', 'enroll_finger', 'enroll_card'].includes(op.kind))
    row.append(busyButton(h('button', {type: 'button', class: 'btn small'}, small ? 'It worked' : 'It worked — mark as done'), settle('succeeded', 'Marked as done.')));
  row.append(busyButton(h('button', {type: 'button', class: 'btn small danger'}, small ? 'Clear' : 'It did not work — clear it'), settle('failed', 'Cleared. You can try again.')));
  return row;
}
function blockers(device, employee, forCapture) {
  const list = [];
  if (!device.commands_enabled) list.push(['Changes are paused for this terminal. Turn on “Allow Omnis to send changes” on the Terminals page.', navLink('Open Terminals', '/terminals')]);
  if (device.intake_paused_until && Date.parse(device.intake_paused_until) > Date.now()) list.push(['An offline test is running on this terminal. Resume collection first.', navLink('Open settings', `/offline-registrations?${params({device: device.device_id})}`)]);
  const pending = devicePending(device);
  if (pending) {
    const who = pending.employee_id === employee.id ? employee.name : (pending.employee_name || pending.employee_id);
    if (pending.state === 'uncertain') list.push([`The terminal’s last request (${OP_LABEL[pending.kind].toLowerCase()} for ${who}) has an unknown result. Check the terminal, then say below whether it worked.`, pending.employee_id === employee.id ? null : resolveButtons(pending)]);
    else if (!(pending.employee_id === employee.id)) list.push([`The terminal is busy: ${OP_LABEL[pending.kind].toLowerCase()} for ${who} (${opStatus(pending, isOnline(device))[0].toLowerCase()}). Wait for it to finish${pending.state === 'queued' ? ' or cancel it' : ''}.`, pending.state === 'queued' ? cancelButton(pending) : null]);
    else list.push(['Wait for the current request to finish.']);
  }
  if (forCapture) {
    if (!employee.active) list.push([`${employee.name} is marked inactive. Activate the profile first.`, navLink('Open profile', `/employees/${encodeURIComponent(employee.id)}/edit`)]);
    if (!isOnline(device)) list.push([`${device.name} is offline${device.last_seen ? ` (last seen ${relTime(device.last_seen)})` : ''}. Face capture needs the terminal online with the person standing at it.`]);
  }
  return list;
}
// One-button flow: add to terminal (if needed) -> terminal confirms -> capture starts automatically.
function latestOp(kind, employee, device) { return enrol.operations.find(op => op.employee_id === employee.id && op.kind === kind && (!device || op.device_id === device.device_id)); }
function terminalName(employee, s) { return (enrol.adv?.key === `${employee.id}:${enrol.deviceId}` ? enrol.adv.name : '') || s?.terminal_name || ''; }
async function ensureOnTerminal(device, employee, s) {
  if (!s.assigned) {
    try {
      const ids = enrol.adv?.key === `${employee.id}:${device.device_id}` ? enrol.adv : {user: s.terminal_user_id, ref: String(s.reference_id)};
      await send(`/api/matrix/devices/${encodeURIComponent(device.device_id)}/assignments`, {employee_id: employee.id, terminal_user_id: ids.user, reference_id: Number(ids.ref)});
    } catch (error) {
      if (error.status === 409) { enrol.advOpen = true; throw Error('That terminal user ID or reference number is already used on this terminal. Open “Technical details” and choose another.'); }
      throw error;
    }
  }
  const name = terminalName(employee, s);
  if (!name || name.length > 15 || !/^[\x20-\x7e]+$/.test(name)) { enrol.advOpen = true; throw Error('The name shown on the terminal must be 1–15 English letters, numbers or spaces (Technical details).'); }
  await send('/api/operations', {employee_id: employee.id, device_id: device.device_id, kind: 'user_sync', terminal_name: name});
}
async function advanceChain(device) {
  const chain = enrol.chain, employee = enrol.employee, s = enrol.suggestion;
  if (!chain || !device || !employee || !s || chain.employeeId !== employee.id || chain.deviceId !== device.device_id || chain.sending) return;
  const sync = latestOp('user_sync', employee, device);
  if (sync && ['failed', 'uncertain', 'cancelled'].includes(sync.state) && Date.parse(sync.created_at) >= chain.started - 5000) { enrol.chain = null; return; }
  if (s.sync_state !== 'succeeded' || devicePending(device)) return;
  chain.sending = true;
  try {
    if (chain.kind === 'copy') {
      await send('/api/face-copies', {employee_id: employee.id, source_device_id: chain.source, target_device_id: device.device_id});
      toast(`${employee.name} is on ${device.name}. Copying the face from ${chain.sourceName}…`);
    } else {
      await send('/api/operations', {employee_id: employee.id, device_id: device.device_id, kind: 'enroll_face'});
      toast(`${employee.name} is on ${device.name}. Face capture is starting — look at the terminal.`);
    }
    enrol.chain = null;
    enrol.operations = await get(`/api/operations?${params({device_id: device.device_id})}`);
  } catch (error) { enrol.chain = null; fail(error); }
}
function step(state, number, title, detail) {
  return h('li', {class: state}, h('span', {class: 'dot'}, state === 'done' ? icon('check') : state === 'busy' ? icon('loader') : state === 'bad' ? icon('alert') : String(number)),
    h('div', {}, h('strong', {}, title), h('span', {}, detail)));
}
function renderFlow(device) {
  const box = $('enrol-flow'), employee = enrol.employee, s = enrol.suggestion;
  box.replaceChildren();
  if (!employee || !device || !s) {
    box.append(h('div', {class: 'enrol-empty'}, !employee ? 'Search for the person to enrol — by name or employee ID.' : 'Choose the terminal where the person is standing.'));
    return;
  }
  const online = isOnline(device), sync = latestOp('user_sync', employee, device), face = latestOp('enroll_face', employee, device);
  const copyOps = (enrol.employeeOps || []).filter(op => op.kind === 'face_write' && op.device_id === device.device_id);
  const synced = s.sync_state === 'succeeded', chain = enrol.chain && enrol.chain.employeeId === employee.id && enrol.chain.deviceId === device.device_id ? enrol.chain : null;
  const faceDone = (face?.state === 'succeeded' && (!sync || Date.parse(face.updated_at) >= Date.parse(sync.created_at) - 1000)) || copyOps[0]?.state === 'succeeded';
  // Header
  box.append(h('div', {class: 'enrol-head'}, h('div', {class: 'who'}, h('strong', {}, `${employee.name} → ${device.name}`),
    h('span', {}, `Employee ${employee.id}${s.assigned ? ` · terminal user ${s.terminal_user_id}` : ''}`)), statusPill(device, true)));
  // Step 1: on terminal
  let s1;
  if (sync && ['queued', 'sent'].includes(sync.state)) s1 = step('busy', 1, `Adding to ${device.name}…`, online ? (sync.state === 'sent' ? 'Terminal is saving the person.' : 'Terminal picks this up within a few seconds.') : 'Terminal is offline — it will receive this when it reconnects.');
  else if (sync?.state === 'uncertain') s1 = step('bad', 1, 'Result unknown', 'The terminal reconnected before confirming. Check the terminal, then choose below.');
  else if (synced) s1 = step('done', 1, `On ${device.name}`, 'The terminal confirmed the person.');
  else if (s.sync_state === 'stale') s1 = step('', 1, 'Details changed', 'The terminal will be updated first.');
  else if (s.sync_state === 'failed' || sync?.state === 'failed') s1 = step('bad', 1, 'Terminal did not accept the person', opResult(sync || {}) || 'Try again; if it repeats, check Technical details.');
  else s1 = step('', 1, `Add to ${device.name}`, 'Done automatically when you start.');
  // Step 2: face
  const copy = copyOps[0];
  let s2;
  if (face && ['queued', 'sent'].includes(face.state) && !faceDone) s2 = step('busy', 2, face.state === 'sent' ? 'Capturing — look at the terminal' : 'Starting capture…', `${employee.name} follows the prompts on ${device.name}.`);
  else if (copy && ['queued', 'sent'].includes(copy.state)) s2 = step('busy', 2, 'Copying face…', 'Sending the face from the other terminal.');
  else if (faceDone) s2 = step('done', 2, copy?.state === 'succeeded' && !(face?.state === 'succeeded') ? 'Face copied' : 'Face captured', relTime((copy?.state === 'succeeded' ? copy : face).updated_at));
  else if (chain) s2 = step('busy', 2, 'Waiting for step 1', chain.kind === 'copy' ? `Then the face is copied from ${chain.sourceName}.` : 'Capture starts automatically right after.');
  else if (face?.state === 'failed') s2 = step('bad', 2, 'Capture did not complete', `${relTime(face.updated_at)}. Try again, or use the terminal’s own screen (below).`);
  else if (face?.state === 'uncertain') s2 = step('bad', 2, 'Result unknown', 'The terminal reconnected during capture. Try a punch, then choose below.');
  else s2 = step('', 2, 'Capture face', 'The person looks at the terminal camera.');
  const s3 = faceDone ? step('done', 3, 'Ready to punch', `Ask ${employee.name} to make a test punch.`) : step('', 3, 'Test punch', 'They punch once to confirm it works.');
  box.append(h('ol', {class: 'timeline'}, s1, s2, s3));

  // Action
  const busy = (sync && ['queued', 'sent', 'uncertain'].includes(sync.state)) || (face && ['queued', 'sent', 'uncertain'].includes(face.state) && !faceDone) || (copy && ['queued', 'sent'].includes(copy.state)) || !!chain;
  const action = h('div', {class: 'enrol-action'});
  const blocked = blockers(device, employee, true);
  if (busy) {
    const pending = devicePending(device);
    if (pending && pending.state === 'queued' && pending.employee_id === employee.id) action.append(h('div', {class: 'btn-row'}, cancelButton(pending, 'Cancel')));
    if (pending && pending.employee_id === employee.id && canResolve(pending)) {
      action.append(h('p', {class: 'instructions'}, pending.kind === 'user_sync'
        ? `${device.name} did not confirm this request. Check on the terminal whether ${employee.name} is there, then choose one.`
        : `${device.name} did not confirm this request. Ask ${employee.name} to try a punch: if the terminal recognises them, it worked.`), resolveButtons(pending));
    }
    if (chain && !pending) action.append(h('div', {class: 'btn-row'}, h('button', {type: 'button', class: 'btn small', onclick: () => { enrol.chain = null; renderFlow(device); }}, 'Stop')));
  } else {
    action.append(h('p', {class: 'instructions'}, faceDone ? `${employee.name}’s face is registered on ${device.name}.`
      : `Ask ${employee.name} to stand in front of ${device.name}, then press the button. It takes about half a minute.`));
    const start = h('button', {type: 'button', class: `btn ${faceDone ? '' : 'primary huge'}`, disabled: blocked.length > 0}, icon('face'), faceDone ? 'Capture again' : 'Start face enrolment');
    busyButton(start, async () => {
      enrol.chain = {kind: 'capture', employeeId: employee.id, deviceId: device.device_id, started: Date.now()};
      try {
        if (!synced) await ensureOnTerminal(device, employee, s);
        enrol.active = true;
        await loadEnrolment();
      } catch (error) { enrol.chain = null; renderFlow(device); throw error; }
    });
    action.append(start);
    for (const [text, extra] of blocked) action.append(reason(text, extra));
  }
  box.append(action);

  // Alternative: copy a face already registered on another terminal (no need to stand at this one).
  const sources = new Map();
  for (const op of enrol.employeeOps || []) if (op.state === 'succeeded' && ['enroll_face', 'face_write'].includes(op.kind) && op.device_id !== device.device_id) sources.set(op.device_id, op.device_name || op.device_id);
  if (!faceDone && !busy && sources.size && can('faces.copy')) {
    const [sourceId, sourceName] = [...sources][0];
    const source = enrol.terminals.find(t => t.device_id === sourceId);
    const copyBtn = h('button', {type: 'button', class: 'btn', disabled: !source || !isOnline(source) || blocked.length > 0}, `Copy from ${sourceName}`);
    busyButton(copyBtn, async () => {
      enrol.chain = {kind: 'copy', source: sourceId, sourceName, employeeId: employee.id, deviceId: device.device_id, started: Date.now()};
      try { if (!synced) await ensureOnTerminal(device, employee, s); enrol.active = true; await loadEnrolment(); }
      catch (error) { enrol.chain = null; renderFlow(device); throw error; }
    });
    box.append(h('div', {class: 'alt-copy'}, h('div', {}, h('strong', {}, `Face already registered on ${sourceName}`),
      h('span', {}, source && isOnline(source) ? 'Copy it here instead — the person doesn’t need to stand at this terminal. (Trial feature.)' : `${sourceName} must be online to copy from it.`)), copyBtn));
  }

  // Technical details (collapsed): identifiers, terminal display name, card, fallback.
  const key = `${employee.id}:${device.device_id}`;
  if (enrol.adv?.key !== key) enrol.adv = {key, user: s.terminal_user_id, ref: String(s.reference_id), name: s.terminal_name};
  const adv = enrol.adv;
  if (s.assigned) { adv.user = s.terminal_user_id; adv.ref = String(s.reference_id); }
  const card = latestOp('enroll_card', employee, device);
  const cardBtn = h('button', {type: 'button', class: 'btn small', disabled: !synced || blocked.length > 0 || busy}, 'Register a card instead');
  busyButton(cardBtn, async () => { await send('/api/operations', {employee_id: employee.id, device_id: device.device_id, kind: 'enroll_card'}); toast(`Show ${employee.name}’s card to ${device.name}.`); await loadEnrolment(); });
  const resync = h('button', {type: 'button', class: 'btn small', disabled: busy || blocked.some(([t]) => !/offline/.test(t))}, 'Send details to terminal again');
  busyButton(resync, async () => { await ensureOnTerminal(device, employee, s); toast('Details sent to the terminal.'); await loadEnrolment(); });
  box.append(h('details', {class: 'more-filters', open: !!enrol.advOpen, ontoggle: e => { enrol.advOpen = e.target.open; }}, h('summary', {}, 'Technical details & other options'),
    h('div', {class: 'form-grid'},
      h('div', {class: 'field'}, h('label', {for: 'adv-user'}, 'Terminal user ID'), h('input', {id: 'adv-user', value: adv.user, maxLength: 15, readOnly: s.assigned, oninput: e => { adv.user = e.target.value; }}),
        h('small', {}, s.assigned ? 'Fixed once assigned.' : 'Suggested automatically. Must be unused on this terminal.')),
      h('div', {class: 'field'}, h('label', {for: 'adv-ref'}, 'Reference number'), h('input', {id: 'adv-ref', type: 'number', min: 1, max: 99999999, value: adv.ref, readOnly: s.assigned, oninput: e => { adv.ref = e.target.value; }}),
        h('small', {}, s.assigned ? 'Fixed once assigned.' : 'Suggested from the employee ID.')),
      h('div', {class: 'field span-2'}, h('label', {for: 'adv-name'}, 'Name shown on the terminal'), h('input', {id: 'adv-name', value: adv.name, maxLength: 15, oninput: e => { adv.name = e.target.value; }}),
        h('small', {}, 'Up to 15 English letters. The full name stays in Omnis.'))),
    h('div', {class: 'btn-row'}, synced ? resync : null, device.face_supported ? cardBtn : null, card ? pill(`Card: ${opStatus(card, online)[0]}`, opStatus(card, online)[1]) : null),
    h('div', {class: 'banner info'}, h('p', {}, h('strong', {}, 'Capture not working? '), 'Use the terminal’s own screen: open the terminal web admin → Manage → Enrollment → Enroll User → Face, enter terminal user ID ',
      h('b', {}, s.terminal_user_id), ', choose one face and follow the prompts.'),
      h('a', {class: 'btn small', href: terminalUrl(device.address), target: '_blank', rel: 'noopener noreferrer'}, 'Open terminal web admin ', icon('external')))));
}
function renderHistory(operations) {
  const body = $('operations'); body.replaceChildren();
  const byDevice = new Map(enrol.terminals.map(t => [t.device_id, t]));
  if (!operations.length) emptyRow(body, 6, 'No activity yet', enrol.employee ? 'Requests for this person appear here.' : 'Requests sent to terminals appear here.');
  for (const op of operations.slice(0, 50)) {
    const [label, tone, busy] = opStatus(op, isOnline(byDevice.get(op.device_id)));
    body.append(h('tr', {}, h('td', {class: 'nowrap'}, timeCell(op.created_at)),
      h('td', {}, op.employee_name || op.employee_id, h('span', {class: 'sub'}, op.employee_id)),
      h('td', {}, op.device_name || op.device_id),
      h('td', {}, OP_LABEL[op.kind] || op.kind),
      h('td', {}, pill(label, tone, {busy})),
      h('td', {}, h('span', {class: 'cell-sub'}, opResult(op)), op.state === 'queued' ? cancelButton(op, 'Cancel') : canResolve(op) ? resolveButtons(op, true) : null)));
  }
}
$('history-scope').addEventListener('change', () => void loadEnrolment());

// ================================================================ PUNCHES
const punchState = {preset: 'today', cursors: [null], page: 0};
const punchPicker = makePicker($('punch-picker'), {inputId: 'punch-employee-input', placeholder: 'Anyone — type a name or ID', onChange: () => resetPunches()});
function presetButtons(container, presets, onPick) {
  container.replaceChildren(...presets.map(([key, label]) => h('button', {type: 'button', 'data-key': key, 'aria-pressed': 'false', onclick: () => onPick(key)}, label)));
}
function markPreset(container, key) { for (const b of container.querySelectorAll('button')) b.setAttribute('aria-pressed', String(b.dataset.key === key)); }
function presetRange(key) {
  const today = todayIST();
  return {today: [today, today], yesterday: [addDays(today, -1), addDays(today, -1)], week: [addDays(today, -6), today], month30: [addDays(today, -29), today],
    thisMonth: [today.slice(0, 8) + '01', today], lastMonth: (() => { const first = addDays(today.slice(0, 8) + '01', -1).slice(0, 8) + '01'; return [first, addDays(today.slice(0, 8) + '01', -1)]; })()}[key];
}
presetButtons($('punch-presets'), [['today', 'Today'], ['yesterday', 'Yesterday'], ['week', 'Last 7 days'], ['month30', 'Last 30 days']], key => {
  [$('punch-start').value, $('punch-end').value] = presetRange(key); punchState.preset = key; markPreset($('punch-presets'), key); resetPunches();
});
function resetPunches() { punchState.cursors = [null]; punchState.page = 0; loadPunches().catch(fail); }
for (const id of ['punch-start', 'punch-end', 'device-filter']) $(id).addEventListener('change', () => {
  if (id !== 'device-filter') { punchState.preset = ''; markPreset($('punch-presets'), ''); }
  resetPunches();
});
let rawTimer = null;
$('employee-filter').addEventListener('input', () => { clearTimeout(rawTimer); rawTimer = setTimeout(resetPunches, 350); });
$('filters').addEventListener('submit', event => { event.preventDefault(); resetPunches(); });
function punchQuery() {
  return {start: $('punch-start').value, end: $('punch-end').value, device_id: $('device-filter').value,
    omnis_employee_id: punchPicker.value?.id || '', employee_id: $('employee-filter').value.trim()};
}
const PAGE_SIZE = 50;
async function loadPunches(first) {
  const generation = navigation;
  if (first) {
    if (!$('punch-start').value && !$('punch-end').value) { [$('punch-start').value, $('punch-end').value] = presetRange('today'); markPreset($('punch-presets'), 'today'); }
    if (current.employee && current.employee !== punchPicker.value?.id) {
      try { punchPicker.set(await get(`/api/employees/${encodeURIComponent(current.employee)}`)); [$('punch-start').value, $('punch-end').value] = presetRange('month30'); markPreset($('punch-presets'), 'month30'); } catch { /* ignore */ }
    }
    const devices = await get('/api/devices');
    const selected = $('device-filter').value;
    $('device-filter').replaceChildren(h('option', {value: ''}, 'All terminals'), ...devices.map(d => h('option', {value: d.id}, d.source === 'simulator' ? `${d.name} (simulator)` : d.name)));
    $('device-filter').value = devices.some(d => d.id === selected) ? selected : '';
    punchState.cursors = [null]; punchState.page = 0;
  }
  const query = punchQuery(), before = punchState.cursors[punchState.page];
  if (query.start && query.end && query.end < query.start) { $('punch-state').textContent = '“To” is before “From”. Fix the dates.'; return; }
  const rows = await get(`/api/punches?${params({...query, limit: PAGE_SIZE + 1, before: before ?? ''})}`);
  if (generation !== navigation) return;
  const page = rows.slice(0, PAGE_SIZE), body = $('punches'); body.replaceChildren();
  if (!page.length) {
    const filtered = query.omnis_employee_id || query.device_id || query.employee_id;
    emptyRow(body, 5, punchState.preset === 'today' && !filtered ? 'No punches yet today' : 'No punches match these filters',
      filtered ? 'Try a wider date range or clear the employee/terminal filters.' : 'Try a wider date range.',
      punchState.preset !== 'week' ? h('button', {type: 'button', class: 'btn small', onclick: () => $('punch-presets').querySelector('[data-key=week]').click()}, 'Show last 7 days') : null);
  }
  for (const p of page) body.append(punchRow(p));
  punchState.cursors[punchState.page + 1] = rows.length > PAGE_SIZE ? page.at(-1).id : undefined;
  $('older').disabled = rows.length <= PAGE_SIZE; $('newer').disabled = punchState.page === 0;
  $('page-label').textContent = page.length ? `Page ${punchState.page + 1} · ${page.length} punches` : '';
  const range = query.start === query.end ? prettyDay(query.start) : `${prettyDay(query.start || '')} – ${query.end ? prettyDay(query.end) : 'now'}`;
  $('punch-state').textContent = `${range}${punchPicker.value ? ` · ${punchPicker.value.name}` : ''}`;
}
$('older').addEventListener('click', () => { if (punchState.cursors[punchState.page + 1] === undefined) return; punchState.page++; loadPunches().then(() => $('punches').closest('.card').scrollIntoView({block: 'start'})).catch(fail); });
$('newer').addEventListener('click', () => { if (!punchState.page) return; punchState.page--; loadPunches().catch(fail); });
busyButton($('export'), async () => {
  const query = punchQuery();
  await download(`/api/punches.csv?${params({...query, limit: 5000})}`, `omnis-punches-${query.start || 'all'}-${query.end || 'now'}.csv`);
  toast('CSV downloaded (up to 5,000 punches matching the filters).');
});

// ================================================================ REPORTS
let reportNext = null, reportQuery = null, reportRequest = 0, reportOptionsLoaded = false;
const reportPicker = makePicker($('report-picker'), {inputId: 'report-employee-input', placeholder: 'Everyone — type a name or ID', onChange: () => {}});
presetButtons($('report-presets'), [['today', 'Today'], ['yesterday', 'Yesterday'], ['week', 'Last 7 days'], ['month30', 'Last 30 days'], ['thisMonth', 'This month'], ['lastMonth', 'Last month']], key => {
  [$('report-start').value, $('report-end').value] = presetRange(key); markPreset($('report-presets'), key); loadReport().catch(fail);
});
for (const id of ['report-start', 'report-end']) $(id).addEventListener('change', () => markPreset($('report-presets'), ''));
async function loadReportsPage(first) {
  if (!first) return;
  if (!$('report-start').value) { [$('report-start').value, $('report-end').value] = presetRange('week'); markPreset($('report-presets'), 'week'); }
  if (!$('punch-import-month').value) $('punch-import-month').value = todayIST().slice(0, 7);
  await Promise.all([loadReport(), loadReportOptions()]);
}
async function loadReportOptions() {
  if (reportOptionsLoaded) return;
  $('report-options-retry').hidden = true; $('report-options-state').textContent = '';
  try {
    const options = await get('/api/reports/filter-options');
    const fill = (id, label, values) => { const select = $(id), value = select.value; select.replaceChildren(h('option', {value: ''}, label), ...values.map(v => h('option', {value: v}, v))); select.value = values.includes(value) ? value : ''; };
    fill('report-contractor', 'All contractors', options.contractors); fill('report-site', 'All locations', options.sites);
    fill('report-employee-site', 'All sites', options.employee_sites || []);
    fill('punch-import-site', 'All sites', options.employee_sites || []);
    reportOptionsLoaded = true;
  } catch (error) { $('report-options-state').textContent = `Could not load contractor and site choices. ${error.message}`; $('report-options-retry').hidden = false; }
}
$('report-options-retry').addEventListener('click', () => void loadReportOptions());
$('report-unassigned').addEventListener('change', event => { if (event.target.checked) $('report-contractor').value = ''; $('report-contractor').disabled = event.target.checked; });
function reportFilters() {
  return {group_by: $('report-group').value, start: $('report-start').value, end: $('report-end').value, employee_id: reportPicker.value?.id || '',
    contractor_name: $('report-contractor').value, site: $('report-site').value, source: $('report-source').value, unassigned: $('report-unassigned').checked,
    employee_group: $('report-employee-group').value, employee_site: $('report-employee-site').value};
}
const REPORT_COLUMNS = {
  employee: [['Employee', r => r.employee_id ? h('td', {}, navLink(r.employee_name, `/employees/${encodeURIComponent(r.employee_id)}/edit`, 'row-link'), h('span', {class: 'sub'}, r.employee_id)) : h('td', {}, h('strong', {class: 'muted'}, 'Not linked'), h('span', {class: 'sub'}, `Terminal user ${r.terminal_user_id} · ${r.unmapped_device_id}`))],
    ['Group', r => r.employee_group ? h('td', {}, h('span', {class: `group-tag ${r.employee_group}`}, GROUP_WORDS[r.employee_group])) : '—'],
    ['Contractor', r => r.contractor_name || '—'], ['Day', r => prettyDay(r.day)], ['Punches', r => r.punches, 'num'],
    ['First punch', r => clockFmt.format(new Date(r.first_punch)), 'nowrap'], ['Last punch', r => clockFmt.format(new Date(r.last_punch)), 'nowrap'], ['Punch location', r => r.site || '—']],
  contractor: [['Contractor', r => r.contractor_name || 'No contractor'], ['People', r => r.employees, 'num'], ['Person-days', r => r.person_days, 'num'], ['Punches', r => r.punches, 'num'],
    ['Not linked', r => r.unmapped_punches, 'num'], ['Terminals', r => r.terminals, 'num'], ['First punch', r => stamp(r.first_punch), 'nowrap'], ['Last punch', r => stamp(r.last_punch), 'nowrap']],
  site: [['Site', r => r.site || '—'], ['People', r => r.employees, 'num'], ['Person-days', r => r.person_days, 'num'], ['Punches', r => r.punches, 'num'],
    ['Not linked', r => r.unmapped_punches, 'num'], ['Terminals', r => r.terminals, 'num'], ['First punch', r => stamp(r.first_punch), 'nowrap'], ['Last punch', r => stamp(r.last_punch), 'nowrap']],
};
function dayPunchToggle(item, row, span) {
  const button = h('button', {type: 'button', class: 'row-toggle', 'aria-expanded': 'false', 'aria-label': 'Show all punches of this day', title: 'Show all punches'}, '+');
  let detail = null;
  button.addEventListener('click', async () => {
    if (detail) { detail.remove(); detail = null; button.textContent = '+'; button.setAttribute('aria-expanded', 'false'); return; }
    const cell = h('td', {colspan: span}, 'Loading…');
    detail = h('tr', {class: 'day-punches'}, cell); row.after(detail);
    button.textContent = '−'; button.setAttribute('aria-expanded', 'true');
    try {
      const data = await get(`/api/reports/attendance/day-punches?${params({day: item.day, site: item.site, employee_id: item.employee_id,
        device_id: item.employee_id ? '' : item.unmapped_device_id, terminal_user_id: item.employee_id ? '' : item.terminal_user_id, source: reportQuery.source, as_of: reportQuery.as_of})}`);
      cell.replaceChildren(h('table', {class: 'mini'}, h('thead', {}, h('tr', {}, h('th', {}, '#'), h('th', {}, 'Time'), h('th', {}, 'Terminal'))),
        h('tbody', {}, data.items.map((p, i) => h('tr', {}, h('td', {}, String(i + 1)), h('td', {class: 'nowrap'}, clockFmt.format(new Date(p.occurred_at))), h('td', {}, p.terminal))))));
    } catch (error) { cell.textContent = `Could not load the punches. ${error.message}`; }
  });
  return button;
}
async function loadReport(append = false) {
  const generation = navigation, mine = ++reportRequest;
  const query = append ? reportQuery : reportFilters();
  if (!query) return;
  if (!append && (!query.start || !query.end)) { $('report-state').textContent = 'Choose both dates.'; return; }
  $('report-state').textContent = 'Loading…';
  const data = await get(`/api/reports/attendance?${params({...query, limit: 100, offset: append ? reportNext || 0 : 0})}`);
  if (generation !== navigation || mine !== reportRequest) return;
  const columns = REPORT_COLUMNS[query.group_by];
  if (!append) {
    reportQuery = {...query, as_of: data.as_of}; $('report-rows').replaceChildren();
    $('report-head').replaceChildren(h('tr', {}, columns.map(([label, , cls]) => h('th', {class: cls === 'num' ? 'num' : ''}, label))));
  }
  if (!data.items.length && !append) emptyRow($('report-rows'), columns.length, 'No punches in this period', 'Try a wider date range or fewer filters.');
  for (const item of data.items) {
    const row = h('tr', {}, columns.map(([, value, cls]) => { const v = value(item); return v instanceof Node && v.tagName === 'TD' ? v : h('td', {class: cls || ''}, v); }));
    if (query.group_by === 'employee') row.firstChild.prepend(dayPunchToggle(item, row, columns.length));
    $('report-rows').append(row);
  }
  reportNext = data.next_offset; $('report-more').hidden = reportNext === null;
  const shown = $('report-rows').querySelectorAll('tr:not(.day-punches):not(:has(td.empty))').length;
  $('report-state').textContent = `${prettyDay(data.start)} – ${prettyDay(data.end)} · ${shown} row${shown === 1 ? '' : 's'}${reportNext === null ? '' : ' (more available)'}`;
}
$('report-filters').addEventListener('submit', event => { event.preventDefault(); loadReport().catch(fail); });
$('report-group').addEventListener('change', () => loadReport().catch(fail));
for (const id of ['report-employee-group', 'report-employee-site']) $(id).addEventListener('change', () => loadReport().catch(fail));
busyButton($('report-more'), () => loadReport(true));
busyButton($('report-export'), async () => {
  const query = reportFilters(), session = sessionId, chunks = []; let offset = 0;
  if (!query.start || !query.end) throw Error('Choose both dates first.');
  do {
    const response = await api(`/api/reports/attendance.csv?${params({...query, limit: 5000, offset})}`);
    let csv = await response.text(); if (session !== sessionId) return;
    if (offset) csv = csv.slice(csv.indexOf('\n') + 1); chunks.push(csv);
    query.as_of = response.headers.get('X-Report-As-Of');
    const next = response.headers.get('X-Next-Offset'); offset = next ? Number(next) : null;
    $('report-state').textContent = `Preparing download · ${chunks.length} part(s)…`;
  } while (offset !== null);
  const url = URL.createObjectURL(new Blob(chunks, {type: 'text/csv;charset=utf-8'})), a = h('a', {href: url, download: `omnis-${query.group_by}-${query.start}-${query.end}.csv`});
  document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 2000);
  $('report-state').textContent = 'Download complete. All matching rows are included; CSV times are UTC, days are IST.';
  toast('Report CSV downloaded.');
});
$('punch-import-form').addEventListener('submit', async event => {
  event.preventDefault();
  const month = $('punch-import-month').value, session = sessionId, button = $('punch-import-download'), status = $('punch-import-status');
  if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(month)) { status.hidden = false; status.textContent = 'Choose a month.'; return; }
  button.disabled = true; status.hidden = false; status.textContent = 'Preparing the Excel file…';
  try {
    const group = $('punch-import-group').value, site = $('punch-import-site').value;
    const suffix = [group, site].filter(Boolean).map(v => '-' + v.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')).join('');
    const response = await download(`/api/reports/punch-import.xlsx?${params({month, employee_group: group, employee_site: site})}`, `punch-import-${month}${suffix}.xlsx`, 120000);
    if (session !== sessionId) return;
    const rows = Number(response.headers.get('X-Punch-Rows')), skipped = Number(response.headers.get('X-Unmapped-Punches'));
    const scope = [group && {worker: 'Workers', staff: 'Staff', none: 'People without a group'}[group], site && `site ${site}`].filter(Boolean).join(', ');
    status.textContent = (rows ? `${rows.toLocaleString('en-IN')} punches exported${scope ? ` (${scope})` : ''}.` : `No linked punches in this month${scope ? ` for ${scope}` : ''} — the file has only the column headings.`)
      + (skipped ? ` ${skipped.toLocaleString('en-IN')} punches from people not linked to an employee were left out.` : '');
    toast('Payroll Excel file downloaded.');
  } catch (error) { if (session === sessionId) status.textContent = error.message; } finally { button.disabled = false; }
});

// ================================================================ USERS FROM TERMINALS (offline registrations)
let offlineCursor = null, offlineReview = null, offlineDeviceKey = '';
async function loadOffline(first, append = false) {
  const generation = navigation;
  const devices = await get('/api/matrix/devices');
  if (generation !== navigation) return;
  const select = $('offline-device'), wanted = first ? (current.device || select.value) : select.value;
  select.replaceChildren(h('option', {value: ''}, 'All terminals'), ...devices.map(d => h('option', {value: d.device_id}, d.name)));
  select.value = devices.some(d => d.device_id === wanted) ? wanted : '';
  const deviceId = select.value, device = devices.find(d => d.device_id === deviceId);
  const query = {status: $('offline-filter').value, limit: 100, device_id: deviceId, after: append ? offlineCursor : ''};
  const [data, jobs, operations] = await Promise.all([get(`/api/offline-registrations?${params(query)}`),
    device ? get(`/api/device-settings-jobs?${params({device_id: deviceId})}`) : Promise.resolve([]),
    device ? get(`/api/operations?${params({device_id: deviceId})}`) : Promise.resolve([])]);
  if (generation !== navigation || deviceId !== $('offline-device').value) return;
  renderOfflineSettings(device, jobs, operations);
  const body = $('offline-users');
  if (!append) body.replaceChildren();
  if (!data.items.length && !append) emptyRow(body, 7, query.status === 'pending' ? 'Nothing to review' : 'No users in this list', 'New IDs appear here after someone is enrolled on a terminal and their events reach Omnis.');
  const words = {pending: ['Needs review', 'warn'], imported: ['Linked', 'ok'], conflict: ['ID conflict', 'bad']};
  for (const entry of data.items) {
    const [word, tone] = words[entry.status] || [entry.status, ''];
    const action = entry.status === 'pending' ? h('button', {type: 'button', class: 'btn small primary', onclick: () => openOfflineReview(entry)}, 'Review')
      : entry.status === 'imported' && entry.employee_id ? navLink('Open employee', `/employees/${encodeURIComponent(entry.employee_id)}/edit`, 'btn small')
      : h('span', {class: 'cell-sub'}, 'Check this user on the terminal before resolving.');
    body.append(h('tr', {}, h('td', {}, entry.device_name, h('span', {class: 'sub'}, entry.site)), h('td', {class: 'mono'}, entry.terminal_user_id || h('span', {class: 'muted'}, 'Not reported')),
      h('td', {class: 'mono'}, entry.reference_id), h('td', {}, timeCell(entry.last_seen)), h('td', {class: 'num'}, entry.event_count), h('td', {}, pill(word, tone)), h('td', {}, action)));
  }
  offlineCursor = data.next; $('offline-more').hidden = !offlineCursor;
}
function setReason(id, text) { $(id).replaceChildren(...(text ? [icon('info'), h('span', {}, text)] : [])); $(id).hidden = !text; }
function renderOfflineSettings(device, jobs, operations) {
  $('offline-terminal-setup').hidden = !device; $('offline-no-device').hidden = !!device;
  if (!device) return;
  if (offlineDeviceKey !== device.device_id) { $('offline-enabled').checked = !!device.offline_registration; $('offline-connection').value = device.connection_mode; offlineDeviceKey = device.device_id; }
  const pending = jobs.find(j => ['queued', 'sent', 'uncertain'].includes(j.state)) || operations.find(j => ['queued', 'sent', 'uncertain'].includes(j.state));
  const paused = device.intake_paused_until && Date.parse(device.intake_paused_until) > Date.now();
  const applyReason = !device.commands_enabled ? 'Turn on “Allow Omnis to send changes” for this terminal on the Terminals page first.' : pending ? 'The terminal is busy with another request. Wait for it to finish.' : paused ? 'Resume collection before changing settings.' : '';
  $('offline-apply').disabled = !!applyReason; setReason('offline-apply-reason', applyReason);
  $('offline-scan').disabled = !device.offline_registration; setReason('offline-scan-reason', device.offline_registration ? '' : 'Turn on local enrolment above first.');
  const testReason = paused ? '' : pending ? 'Wait for the current terminal request to finish.' : !device.offline_registration ? 'Apply the local enrolment setting first.' : jobs[0]?.state !== 'succeeded' ? 'Wait until the terminal confirms the local enrolment setting.' : '';
  $('offline-test-start').disabled = !!paused || !!testReason; $('offline-test-resume').disabled = !paused; setReason('offline-test-reason', testReason);
  $('offline-test-status').textContent = paused ? `Offline test running. Omnis is not accepting this terminal’s events until ${stamp(device.intake_paused_until)}. Resume to collect its backlog.` : 'Collection is running normally. The offline test pauses collection for this terminal only and ends automatically after 10 minutes.';
  $('offline-terminal-status').textContent = `${device.name}: local enrolment ${device.offline_registration ? 'on' : 'off'} · ${device.connection_mode === 'internet' ? 'remote site over internet (HTTPS)' : 'office network (any office IP)'} · last contact ${relTime(device.last_seen)}${device.last_peer_ip ? ` from ${device.last_peer_ip}` : ''}`;
  const body = $('offline-jobs'); body.replaceChildren();
  if (!jobs.length) emptyRow(body, 4, 'No setting changes yet');
  for (const job of jobs.slice(0, 10)) { const [label, tone, busy] = opStatus(job, true); body.append(h('tr', {}, h('td', {}, timeCell(job.created_at)), h('td', {}, 'Local enrolment setting'), h('td', {}, pill(label, tone, {busy})), h('td', {}, opResult(job)))); }
}
function importAction() { return $('offline-import-form').querySelector('input[name=import-action]:checked').value; }
function syncImportAction() { const create = importAction() === 'create'; $('offline-name-field').hidden = !create; $('offline-site-field').hidden = !create; $('offline-import-name').required = create; $('offline-import-site').required = create; }
for (const radio of document.querySelectorAll('input[name=import-action]')) radio.addEventListener('change', syncImportAction);
function openOfflineReview(entry) {
  offlineReview = entry; $('offline-import-form').reset(); $('offline-import-error').hidden = true;
  $('offline-import-summary').textContent = `${entry.device_name}: terminal user ${entry.terminal_user_id || '(not reported)'}, reference ${entry.reference_id}. Terminals don’t send full names, so enter the details below. Face data and punches are not changed.`;
  $('offline-import-employee').value = /^[A-Za-z0-9._-]{1,80}$/.test(entry.terminal_user_id) ? entry.terminal_user_id : '';
  $('offline-import-user').value = entry.terminal_user_id; $('offline-import-user').readOnly = !!entry.terminal_user_id; void loadSiteOptions().then(() => setSite($('offline-import-site'), entry.site)); setSite($('offline-import-site'), entry.site);
  syncImportAction(); openDialog($('import-dialog')); $('offline-import-employee').focus();
}
$('offline-import-form').addEventListener('submit', async event => {
  event.preventDefault(); if (!offlineReview) return;
  $('offline-import-save').disabled = true; $('offline-import-error').hidden = true;
  const data = {action: importAction(), employee_id: $('offline-import-employee').value.trim(), terminal_user_id: $('offline-import-user').value.trim()};
  if (data.action === 'create') { data.name = $('offline-import-name').value.trim(); data.site = $('offline-import-site').value.trim(); }
  try {
    const result = await send(`/api/offline-registrations/${encodeURIComponent(offlineReview.id)}/import`, data);
    $('import-dialog').close(); offlineReview = null; toast(`Linked to employee ${result.employee_id}. Their punches now show the name.`); await loadOffline();
  } catch (error) { $('offline-import-error').textContent = error.message; $('offline-import-error').hidden = false; } finally { $('offline-import-save').disabled = false; }
});
$('offline-device').addEventListener('change', () => { offlineDeviceKey = ''; history.replaceState(null, '', '/offline-registrations' + ($('offline-device').value ? `?${params({device: $('offline-device').value})}` : '')); loadOffline().catch(fail); });
$('offline-filter').addEventListener('change', () => loadOffline().catch(fail));
$('offline-selection').addEventListener('submit', event => { event.preventDefault(); loadOffline().catch(fail); });
busyButton($('offline-more'), () => loadOffline(false, true));
$('offline-policy-form').addEventListener('submit', async event => {
  event.preventDefault(); const id = $('offline-device').value; if (!id) return; $('offline-apply').disabled = true;
  try { await send(`/api/matrix/devices/${encodeURIComponent(id)}/offline-registration`, {enabled: $('offline-enabled').checked}, 'PUT'); toast('Setting sent. Wait for the terminal to confirm before disconnecting it.'); }
  catch (error) { fail(error); }
  await loadOffline().catch(fail);
});
$('offline-connection-form').addEventListener('submit', async event => {
  event.preventDefault(); const id = $('offline-device').value; if (!id) return;
  try { await send(`/api/matrix/devices/${encodeURIComponent(id)}/connection`, {connection_mode: $('offline-connection').value}, 'PUT'); toast($('offline-connection').value === 'internet' ? 'Policy updated: the terminal must connect over HTTPS (omnis.parason.io, port 443); any IP is accepted.' : 'Policy updated: the terminal may connect from any IP on the office network.'); await loadOffline(); }
  catch (error) { fail(error); }
});
busyButton($('offline-scan'), async () => {
  const id = $('offline-device').value; if (!id) return;
  const result = await send(`/api/matrix/devices/${encodeURIComponent(id)}/scan-offline-users`);
  toast(`Checked ${result.processed} received events.${result.batch_full ? ' Run it again to check the next batch.' : ''}`); await loadOffline();
});
for (const [id, paused] of [['offline-test-start', true], ['offline-test-resume', false]]) busyButton($(id), async () => {
  const device = $('offline-device').value; if (!device) return;
  await send(`/api/matrix/devices/${encodeURIComponent(device)}/offline-test`, {paused}, 'PUT');
  toast(paused ? 'Offline test started. Enrol and punch on the terminal, then resume collection. It resumes automatically after 10 minutes.' : 'Collection resumed. Wait for the terminal to reconnect.');
  await loadOffline();
});

// ---------------------------------------------------------------- start
// ================================================================ ADMINISTRATION: USERS
const ROLE_HELP = {
  owner: 'Everything, including users, sites, email settings and the audit log. Always all sites.',
  terminal_manager: 'Adds and configures terminals. Can view employees and punches. Cannot edit employees or export.',
  hr_admin: 'Adds and edits employees, sets them up on terminals, captures and copies faces, reports and exports.',
  enrolment_operator: 'For a site desk: puts people on terminals and captures or copies faces. Cannot edit employee details.',
  viewer: 'Read-only punches and reports. Can be limited to one contractor. Export is optional.',
};
const PERM_WORDS = [
  ['dashboard.view', 'Overview'], ['employees.view', 'See employees'], ['employees.edit', 'Add / edit employees'], ['employees.delete', 'Delete employees'],
  ['enrolment.run', 'Put people on terminals, capture faces'], ['faces.copy', 'Copy faces between terminals'],
  ['offline.import', 'Link users created on terminals'], ['terminals.view', 'See terminals'], ['terminals.manage', 'Add / configure terminals'],
  ['punches.view', 'Punch history'], ['reports.view', 'Reports'], ['data.export', 'Download CSV / Excel'],
  ['users.manage', 'Manage users'], ['sites.manage', 'Manage sites and contractors'], ['settings.manage', 'Email settings'], ['audit.view', 'Audit log'],
];
let usersData = null, editingUser = null, contractorList = null;
async function loadUsers() {
  const generation = navigation;
  const data = await get('/api/users');
  if (generation !== navigation) return;
  usersData = data;
  const body = $('users-rows'); body.replaceChildren();
  for (const u of data.items) {
    const status = !u.active ? pill('Deactivated') : u.locked_until && Date.parse(u.locked_until) > Date.now() ? pill('Locked', 'bad')
      : !u.password_set ? pill(u.setup_pending ? 'Invited' : 'Invite expired', 'warn') : !u.mfa_ready ? pill('Authenticator not set up', 'warn') : pill('Active', 'ok');
    const codeBy = u.mfa_method_effective === 'email' ? 'Code by email' : u.mfa_method_effective === 'both' ? 'Code by app or email' : '';
    const sites = u.all_sites ? h('span', {class: 'muted'}, 'All sites') : u.sites.join(', ');
    body.append(h('tr', {},
      h('td', {}, h('strong', {}, u.name, me && u.id === me.id ? h('span', {class: 'muted'}, ' (you)') : null), h('span', {class: 'sub'}, u.email)),
      h('td', {}, u.role_label, u.contractor_name ? h('span', {class: 'sub'}, `Contractor: ${u.contractor_name}`) : null, u.can_export && u.role !== 'owner' ? h('span', {class: 'sub'}, 'Can export') : null, codeBy ? h('span', {class: 'sub'}, codeBy) : null),
      h('td', {}, sites), h('td', {}, status),
      h('td', {}, u.last_login_at ? timeCell(u.last_login_at) : h('span', {class: 'muted'}, 'Never'), u.last_login_ip ? h('span', {class: 'sub'}, u.last_login_ip) : null),
      h('td', {class: 'num'}, h('button', {type: 'button', class: 'btn small', onclick: () => openUserDialog(u)}, icon('pencil'), 'Manage'))));
  }
  const head = $('role-matrix-head'), matrix = $('role-matrix');
  head.replaceChildren(h('tr', {}, h('th', {}, 'Can…'), data.roles.map(r => h('th', {class: 'center'}, r.label))));
  matrix.replaceChildren(...PERM_WORDS.map(([perm, words]) => h('tr', {}, h('td', {}, words),
    data.roles.map(r => h('td', {class: 'center'}, r.permissions.includes(perm) ? icon('check') : perm === 'data.export' && ['hr_admin', 'viewer'].includes(r.id) ? h('span', {class: 'muted'}, 'optional') : h('span', {class: 'sr-only'}, 'no'))))));
}
async function contractors() {
  if (contractorList) return contractorList;
  try { contractorList = (await contractorNames(true)).filter(c => c.active).map(c => c.name); } catch { contractorList = []; }
  return contractorList;
}
function selectedRole() { return $('user-form').querySelector('input[name=user-role]:checked')?.value || ''; }
function syncUserForm() {
  const role = selectedRole(), owner = role === 'owner';
  $('user-sites-field').hidden = owner;
  $('user-contractor-field').hidden = role !== 'viewer';
  $('user-export-field').hidden = !['hr_admin', 'viewer'].includes(role);
  $('user-mfa-field').hidden = !(usersData?.email_code_roles || []).includes(role);
  const all = $('user-all-sites').checked;
  for (const box of $('user-sites').querySelectorAll('input')) box.disabled = all;
}
async function openUserDialog(user = null) {
  editingUser = user;
  const form = $('user-form'); form.reset(); $('user-error').hidden = true;
  $('user-dialog-title').textContent = user ? `Manage ${user.name}` : 'Add user';
  $('user-save').textContent = user ? 'Save changes' : 'Add user and send invitation';
  $('user-email').value = user?.email || ''; $('user-email').readOnly = !!user;
  $('user-name').value = user?.name || '';
  const roles = usersData?.roles || [];
  $('user-roles').replaceChildren(...roles.map(r => h('label', {class: 'radio-card'},
    h('input', {type: 'radio', name: 'user-role', value: r.id, checked: (user?.role || 'viewer') === r.id, onchange: () => {
      if (r.id === 'hr_admin' && !editingUser) $('user-export').checked = true;
      syncUserForm(); }}),
    h('span', {}, h('strong', {}, r.label), h('small', {}, ROLE_HELP[r.id] || '')))));
  await loadSiteOptions();
  $('user-all-sites').checked = user ? user.all_sites : false;
  $('user-sites').replaceChildren(...siteList.filter(site => site.active || user?.sites.includes(site.name)).map(site => h('label', {class: 'check'},
    h('input', {type: 'checkbox', value: site.name, checked: !!user?.sites.includes(site.name)}), site.name)));
  const list = await contractors();
  $('user-contractor').replaceChildren(h('option', {value: ''}, 'All contractors'), ...list.map(c => h('option', {value: c}, c)));
  if (user?.contractor_name && !list.includes(user.contractor_name)) $('user-contractor').append(h('option', {value: user.contractor_name}, user.contractor_name));
  $('user-contractor').value = user?.contractor_name || '';
  $('user-export').checked = user ? user.can_export : false;
  $('user-mfa').value = user?.mfa_method || 'app';
  $('user-active').checked = user ? user.active : true; $('user-active-field').hidden = !user;
  const actions = $('user-admin-actions'); actions.replaceChildren();
  if (user) {
    const linkLabel = user.password_set ? 'Send password-reset link' : 'Resend invitation';
    const action = (label, iconName, path, done) => {
      const button = h('button', {type: 'button', class: 'btn small'}, icon(iconName), label);
      busyButton(button, async () => { const result = await send(path); done(result); await loadUsers(); editingUser = usersData.items.find(u => u.id === user.id) || editingUser; });
      return button;
    };
    actions.append(action(linkLabel, 'mail', `/api/users/${user.id}/send-link`, result => linkResult(result, user)));
    if (user.mfa_enabled) actions.append(action('Reset authenticator', 'key', `/api/users/${user.id}/reset-mfa`, () => toast(`${user.name} will set up the authenticator again at the next sign-in.`)));
    if (user.locked_until && Date.parse(user.locked_until) > Date.now()) actions.append(action('Unlock', 'shield', `/api/users/${user.id}/unlock`, () => toast(`${user.name} is unlocked.`)));
    if (user.active_sessions) actions.append(action(`Sign out everywhere (${user.active_sessions})`, 'logout', `/api/users/${user.id}/end-sessions`, () => toast(`${user.name} was signed out.`)));
  }
  syncUserForm();
  openDialog($('user-dialog')); (user ? $('user-name') : $('user-email')).focus();
}
function linkResult(result, user) {
  const what = result.purpose === 'setup' ? 'invitation' : 'password-reset link';
  if (result.email_sent) { toast(`The ${what} was emailed to ${user.email}.`); return; }
  showLink(`Email couldn’t be sent (${result.email_error}). Give ${user.name} this ${what} yourself.`, result.url || result.setup_url);
}
function showLink(text, url) {
  $('link-dialog-text').textContent = text; $('link-dialog-url').textContent = url;
  $('link-dialog-copy').onclick = () => navigator.clipboard.writeText(url).then(() => toast('Link copied.'), () => toast('Copy failed; select the link and copy it.', 'error'));
  openDialog($('link-dialog'));
}
$('add-user').addEventListener('click', () => void openUserDialog());
$('user-all-sites').addEventListener('change', syncUserForm);
$('user-form').addEventListener('submit', async event => {
  event.preventDefault(); $('user-error').hidden = true;
  const role = selectedRole();
  if (!role) { $('user-error').textContent = 'Choose a role.'; $('user-error').hidden = false; return; }
  const data = {name: $('user-name').value.trim(), role, all_sites: $('user-all-sites').checked,
    sites: [...$('user-sites').querySelectorAll('input:checked')].map(box => box.value),
    contractor_name: $('user-contractor').value, can_export: $('user-export').checked,
    mfa_method: $('user-mfa-field').hidden ? 'app' : $('user-mfa').value};
  if (role !== 'owner' && !data.all_sites && !data.sites.length) { $('user-error').textContent = 'Tick at least one site, or “All sites”.'; $('user-error').hidden = false; return; }
  $('user-save').disabled = true;
  try {
    if (editingUser) {
      data.active = $('user-active').checked;
      await send(`/api/users/${editingUser.id}`, data, 'PUT');
      $('user-dialog').close(); toast(`${data.name} updated. Any change to access applies immediately.`);
    } else {
      data.email = $('user-email').value.trim();
      const result = await send('/api/users', data);
      $('user-dialog').close();
      if (result.email_sent) toast(`Invitation emailed to ${data.email}. The link works for 24 hours.`);
      else showLink(`The user was created, but the invitation email couldn’t be sent (${result.email_error}). Give ${data.name} this link yourself; it works once, for 24 hours.`, result.setup_url);
    }
    await loadUsers();
  } catch (error) { $('user-error').textContent = error.message; $('user-error').hidden = false; } finally { $('user-save').disabled = false; }
});

// ================================================================ ADMINISTRATION: SITES
async function loadSites() {
  const generation = navigation;
  const sites = await get('/api/sites');
  if (generation !== navigation) return;
  siteList = sites; siteOptionsLoaded = true;
  const body = $('sites-rows'); body.replaceChildren();
  if (!sites.length) emptyRow(body, 6, 'No sites yet', 'Add the first site above.');
  for (const site of sites) {
    const rename = h('button', {type: 'button', class: 'btn small'}, icon('pencil'), 'Rename');
    busyButton(rename, async () => {
      const name = prompt(`New name for “${site.name}”. Employees, terminals and users on this site are updated too.`, site.name);
      if (!name || name.trim() === site.name) return;
      await send(`/api/sites/${encodeURIComponent(site.name)}`, {name: name.trim()}, 'PUT'); toast('Site renamed everywhere.'); await loadSites();
    });
    const toggle = h('button', {type: 'button', class: 'btn small ghost'}, site.active ? 'Deactivate' : 'Activate');
    busyButton(toggle, async () => { await send(`/api/sites/${encodeURIComponent(site.name)}`, {active: !site.active}, 'PUT'); await loadSites(); });
    body.append(h('tr', {}, h('td', {}, h('strong', {}, site.name)), h('td', {class: 'num'}, site.employees ?? '—'), h('td', {class: 'num'}, site.terminals ?? '—'),
      h('td', {class: 'num'}, site.users ?? '—'), h('td', {}, site.active ? pill('Active', 'ok') : pill('Inactive')), h('td', {class: 'num nowrap'}, rename, ' ', toggle)));
  }
}
async function loadContractors() {
  const generation = navigation;
  const list = await get('/api/contractors');
  if (generation !== navigation) return;
  contractorMaster = list; contractorList = null;
  const body = $('contractors-rows'); body.replaceChildren();
  if (!list.length) emptyRow(body, 5, 'No contractors yet', 'Add the first contractor above.');
  for (const item of list) {
    const rename = h('button', {type: 'button', class: 'btn small'}, icon('pencil'), 'Rename');
    busyButton(rename, async () => {
      const name = prompt(`New name for “${item.name}”. Employees and users of this contractor are updated too.`, item.name);
      if (!name || name.trim() === item.name) return;
      await send(`/api/contractors/${encodeURIComponent(item.name)}`, {name: name.trim()}, 'PUT'); toast('Contractor renamed everywhere.'); await loadContractors();
    });
    const toggle = h('button', {type: 'button', class: 'btn small ghost'}, item.active ? 'Deactivate' : 'Activate');
    busyButton(toggle, async () => { await send(`/api/contractors/${encodeURIComponent(item.name)}`, {active: !item.active}, 'PUT'); await loadContractors(); });
    body.append(h('tr', {}, h('td', {}, h('strong', {}, item.name)), h('td', {class: 'num'}, item.employees ?? '—'), h('td', {class: 'num'}, item.users ?? '—'),
      h('td', {}, item.active ? pill('Active', 'ok') : pill('Inactive')), h('td', {class: 'num nowrap'}, rename, ' ', toggle)));
  }
}
$('contractor-form').addEventListener('submit', async event => {
  event.preventDefault();
  try { await send('/api/contractors', {name: $('contractor-name').value.trim()}); $('contractor-name').value = ''; toast('Contractor added.'); await loadContractors(); } catch (error) { fail(error); }
});
$('site-form').addEventListener('submit', async event => {
  event.preventDefault();
  try { await send('/api/sites', {name: $('site-name').value.trim()}); $('site-name').value = ''; toast('Site added.'); await loadSites(); } catch (error) { fail(error); }
});

// ================================================================ ADMINISTRATION: HRMS FEED
let hrmsFeed = null;
async function loadHrmsFeed() {
  const generation = navigation;
  const feed = await get('/api/hrms-feed');
  if (generation !== navigation) return;
  hrmsFeed = feed;
  $('hrms-status').textContent = !feed.configured ? 'Not set up yet. PeoplePro cannot read punches until a login is created.'
    : feed.enabled ? 'On: PeoplePro can read punches.' : 'Paused: PeoplePro is refused until the feed is resumed.';
  const facts = $('hrms-facts'); facts.replaceChildren();
  if (feed.configured) {
    facts.append(h('dt', {}, 'Username'), h('dd', {class: 'mono'}, feed.username),
      h('dt', {}, 'Password last replaced'), h('dd', {title: stampSec(feed.rotated_at)}, relTime(feed.rotated_at)),
      h('dt', {}, 'Last read'), h('dd', feed.last_used_at ? {title: stampSec(feed.last_used_at)} : {},
        feed.last_used_at ? `${relTime(feed.last_used_at)} from ${feed.last_used_ip}` : 'Never'));
    if (document.activeElement !== $('hrms-networks')) $('hrms-networks').value = feed.allowed_networks;
  }
  $('hrms-issue-label').textContent = feed.configured ? 'Replace password' : 'Create feed login';
  for (const id of ['hrms-save-networks', 'hrms-toggle', 'hrms-remove']) $(id).hidden = !feed.configured;
  $('hrms-toggle').textContent = feed.enabled ? 'Pause feed' : 'Resume feed';
  const n = feed.waiting_for_employee;
  $('hrms-waiting').textContent = n ? `${n} punch${n === 1 ? '' : 'es'} from terminal users with no employee in Omnis ${n === 1 ? 'is' : 'are'} not sent yet. Assign those terminal users to employees and the punches follow.`
    : 'Every terminal punch has an employee; nothing is held back.';
}
$('hrms-form').addEventListener('submit', async event => {
  event.preventDefault();
  if (hrmsFeed?.configured && !window.confirm('Replace the feed password? PeoplePro stops reading until the new password is entered there.')) return;
  $('hrms-issue').disabled = true;
  try {
    const issued = await send('/api/hrms-feed/password', {allowed_networks: $('hrms-networks').value.trim()});
    $('hrms-password').value = issued.password; $('hrms-secret').hidden = false;
    toast('Feed login ready. Copy the password now.'); await loadHrmsFeed();
  } catch (error) { fail(error); } finally { $('hrms-issue').disabled = false; }
});
$('hrms-copy').addEventListener('click', async () => {
  try { await navigator.clipboard.writeText($('hrms-password').value); toast('Password copied.'); }
  catch { $('hrms-password').select(); toast('Select and copy the password by hand.', 'error'); }
});
$('hrms-save-networks').addEventListener('click', async () => {
  try { await send('/api/hrms-feed', {allowed_networks: $('hrms-networks').value.trim()}, 'PUT'); toast('Allowed addresses saved.'); await loadHrmsFeed(); }
  catch (error) { fail(error); }
});
$('hrms-toggle').addEventListener('click', async () => {
  try { await send('/api/hrms-feed', {enabled: !hrmsFeed.enabled}, 'PUT'); toast(hrmsFeed.enabled ? 'Feed paused.' : 'Feed resumed.'); await loadHrmsFeed(); }
  catch (error) { fail(error); }
});
$('hrms-remove').addEventListener('click', async () => {
  if (!window.confirm('Remove the feed login? PeoplePro will no longer be able to read punches from Omnis.')) return;
  try { await send('/api/hrms-feed', undefined, 'DELETE'); $('hrms-secret').hidden = true; $('hrms-password').value = ''; toast('Feed login removed.'); await loadHrmsFeed(); }
  catch (error) { fail(error); }
});

// ================================================================ ADMINISTRATION: EMAIL
async function loadEmailSettings() {
  const generation = navigation;
  const settings = await get('/api/settings/email');
  if (generation !== navigation) return;
  $('smtp-host').value = settings.smtp_host; $('smtp-port').value = settings.smtp_port; $('smtp-username').value = settings.smtp_username;
  $('smtp-password').value = ''; $('smtp-password').placeholder = settings.smtp_password_set ? '•••••••• saved — leave blank to keep' : 'Paste the SMTP password';
  $('smtp-from').value = settings.smtp_from_email; $('smtp-from-name').value = settings.smtp_from_name; $('public-url').value = settings.public_url;
  $('email-status').textContent = settings.configured ? 'Ready: invitations and reset links are emailed.' : 'Not set up yet. Until it is, you’ll be shown invitation links to pass on yourself.';
  if (!$('email-test-to').value && me && me.email.includes('@')) $('email-test-to').value = me.email;
  const signIn = await get('/api/settings/sign-in');
  if (generation !== navigation) return;
  $('signin-roles').replaceChildren(...signIn.eligible_roles.map(role => h('label', {class: 'check'},
    h('input', {type: 'checkbox', value: role.id, checked: signIn.email_code_roles.includes(role.id)}),
    role.label, role.users ? h('small', {}, ` ${role.users} user${role.users === 1 ? '' : 's'} set to email`) : null)));
  $('signin-status').textContent = !signIn.email_configured ? 'Email is not set up yet, so codes cannot be sent. Finish the section above first.'
    : signIn.email_code_roles.length ? 'On for the ticked roles.' : 'Off: everyone uses the authenticator app.';
}
$('signin-form').addEventListener('submit', async event => {
  event.preventDefault(); $('signin-save').disabled = true;
  const roles = [...$('signin-roles').querySelectorAll('input:checked')].map(box => box.value);
  try { await send('/api/settings/sign-in', {email_code_roles: roles}, 'PUT'); toast('Saved.'); await loadEmailSettings(); }
  catch (error) { fail(error); } finally { $('signin-save').disabled = false; }
});
$('email-form').addEventListener('submit', async event => {
  event.preventDefault(); $('email-save').disabled = true;
  const data = {smtp_host: $('smtp-host').value.trim(), smtp_port: Number($('smtp-port').value), smtp_username: $('smtp-username').value.trim(),
    smtp_from_email: $('smtp-from').value.trim(), smtp_from_name: $('smtp-from-name').value.trim(), public_url: $('public-url').value.trim()};
  if ($('smtp-password').value) data.smtp_password = $('smtp-password').value;
  try { await send('/api/settings/email', data, 'PUT'); toast('Email settings saved. Send a test email to check them.'); await loadEmailSettings(); }
  catch (error) { fail(error); } finally { $('email-save').disabled = false; }
});
$('email-test-form').addEventListener('submit', async event => {
  event.preventDefault(); $('email-test-send').disabled = true;
  try { const result = await send('/api/settings/email/test', {to: $('email-test-to').value.trim()}); toast(`Test email sent to ${result.to}. Check the inbox (and spam folder).`); }
  catch (error) { toast(`Test failed: ${error.message}`, 'error', 12000); } finally { $('email-test-send').disabled = false; }
});

// ================================================================ ADMINISTRATION: AUDIT LOG
let auditOldest = null;
const AUDIT_WORDS = {'operation.resolved': 'Unanswered terminal request cleared', 'data.exported': 'Downloaded data', 'auth.email_code_sent': 'Sign-in code emailed', 'auth.email_code_used': 'Signed in with an emailed code',
  'auth.email_code_not_sent': 'Sign-in code email failed', 'settings.sign_in_updated': 'Email sign-in code roles changed', 'auth.signed_in': 'Signed in', 'auth.password_failed': 'Wrong password', 'auth.mfa_failed': 'Wrong authenticator code',
  'auth.recovery_code_used': 'Used a recovery code', 'auth.inactive_user': 'Deactivated user tried to sign in', 'user.created': 'User added',
  'user.updated': 'User changed', 'user.mfa_enabled': 'Authenticator set up', 'user.mfa_reset': 'Authenticator reset', 'user.password_set': 'Password set (invitation)',
  'user.password_reset': 'Password reset by link', 'user.password_changed': 'Password changed', 'user.unlocked': 'Account unlocked',
  'user.setup_link_issued': 'Invitation link issued', 'user.reset_link_issued': 'Reset link issued', 'user.reset_requested': 'Forgot-password email requested',
  'user.sessions_revoked': 'Signed out everywhere', 'user.other_sessions_ended': 'Signed out other devices', 'user.recovery_codes_regenerated': 'New recovery codes',
  'user.owner_recovered_cli': 'Owner access restored from server console', 'contractor.created': 'Contractor added', 'contractor.renamed': 'Contractor renamed', 'contractor.activated': 'Contractor activated', 'contractor.deactivated': 'Contractor deactivated', 'site.created': 'Site added', 'site.renamed': 'Site renamed',
  'site.activated': 'Site activated', 'site.deactivated': 'Site deactivated', 'settings.email_updated': 'Email settings changed',
  'settings.email_test_sent': 'Test email sent', 'employee.created': 'Employee added', 'employee.updated': 'Employee changed'};
async function loadAudit(first = true, more = false) {
  const generation = navigation;
  const rows = await get(`/api/audit?${params({limit: 100, action: $('audit-action').value, before: more ? auditOldest : ''})}`);
  if (generation !== navigation) return;
  const body = $('audit-rows'); if (!more) body.replaceChildren();
  if (!rows.length && !more) emptyRow(body, 4, 'Nothing recorded yet', '');
  for (const r of rows) body.append(h('tr', {}, h('td', {class: 'nowrap'}, timeCell(r.at)),
    h('td', {}, r.actor || h('span', {class: 'muted'}, r.action.startsWith('matrix.') || r.action.startsWith('operation.') ? 'Terminal' : 'System')),
    h('td', {}, AUDIT_WORDS[r.action] || r.action), h('td', {class: 'wrap-cell'}, [r.device_id, r.detail].filter(Boolean).join(' · '))));
  auditOldest = rows.length ? rows[rows.length - 1].id : auditOldest;
  $('audit-more').hidden = rows.length < 100;
}
$('audit-action').addEventListener('change', () => loadAudit().catch(fail));
busyButton($('audit-more'), () => loadAudit(false, true));

// ================================================================ MY PROFILE
async function loadProfile() {
  const generation = navigation;
  if (me?.via_token) { $('my-details').replaceChildren(h('dt', {}, 'Signed in with'), h('dd', {}, 'Administrator token (emergency access)')); return; }
  const p = await get('/api/profile');
  if (generation !== navigation) return;
  $('my-details').replaceChildren(
    h('dt', {}, 'Name'), h('dd', {}, p.name), h('dt', {}, 'Email'), h('dd', {}, p.email), h('dt', {}, 'Role'), h('dd', {}, p.role_label),
    h('dt', {}, 'Sites'), h('dd', {}, p.all_sites ? 'All sites' : p.sites.join(', ')),
    ...(p.contractor_name ? [h('dt', {}, 'Contractor'), h('dd', {}, p.contractor_name)] : []),
    h('dt', {}, 'Exports'), h('dd', {}, p.can_export ? 'Allowed' : 'Not allowed'),
    h('dt', {}, 'Password changed'), h('dd', {}, p.password_changed_at ? timeCell(p.password_changed_at) : '—'));
  $('my-mfa').textContent = (p.mfa_method_effective === 'email' ? 'Your sign-in code is sent to your email.'
    : p.mfa_method_effective === 'both' ? 'You can use the authenticator app or an emailed code.' : 'Authenticator app is on.')
    + (p.mfa_enabled ? ` ${p.recovery_codes_left} of 10 recovery codes left.` : '');
  $('recovery-form').hidden = !p.mfa_enabled;
  const list = $('my-sessions'); list.replaceChildren();
  for (const session of p.sessions) list.append(h('li', {}, h('div', {class: 'al-name'}, h('strong', {}, session.current ? 'This browser' : browserName(session.user_agent)),
    h('span', {}, `${session.ip} · signed in ${relTime(session.created_at)} · active ${relTime(session.last_seen)}`)), session.current ? pill('Current', 'ok') : null));
  $('end-other-sessions').hidden = p.sessions.length < 2;
}
function browserName(agent) {
  if (!agent) return 'Another browser';
  const name = /Edg\//.test(agent) ? 'Edge' : /Chrome\//.test(agent) ? 'Chrome' : /Firefox\//.test(agent) ? 'Firefox' : /Safari\//.test(agent) ? 'Safari' : 'Browser';
  const os = /Windows/.test(agent) ? 'Windows' : /Android/.test(agent) ? 'Android' : /iPhone|iPad/.test(agent) ? 'iPhone/iPad' : /Mac OS/.test(agent) ? 'Mac' : /Linux/.test(agent) ? 'Linux' : '';
  return `${name}${os ? ' on ' + os : ''}`;
}
$('password-form').addEventListener('submit', async event => {
  event.preventDefault(); $('pw-error').hidden = true;
  if ($('pw-new').value !== $('pw-confirm').value) { $('pw-error').textContent = 'The two new passwords don’t match.'; $('pw-error').hidden = false; return; }
  try {
    await send('/api/profile/password', {current_password: $('pw-current').value, new_password: $('pw-new').value});
    event.target.reset(); toast('Password changed. Other devices were signed out.'); await loadProfile();
  } catch (error) { $('pw-error').textContent = error.message; $('pw-error').hidden = false; }
});
$('recovery-form').addEventListener('submit', async event => {
  event.preventDefault();
  try {
    const result = await send('/api/profile/recovery-codes', {code: $('recovery-code').value.replace(/\s/g, '')});
    $('recovery-code').value = '';
    const box = $('my-new-codes'); box.hidden = false;
    box.replaceChildren(h('div', {class: 'banner warn'}, h('strong', {}, 'New recovery codes — save them now. The old ones no longer work.')),
      h('ul', {class: 'code-grid mono'}, result.recovery_codes.map(code => h('li', {}, code))), copyButton(result.recovery_codes.join('\n'), 'recovery codes'));
    await loadProfile();
  } catch (error) { fail(error); }
});
busyButton($('end-other-sessions'), async () => { await send('/api/profile/sessions/end-others'); toast('Other devices were signed out.'); await loadProfile(); });

// ================================================================ DELETE EMPLOYEES (Owner)
const selectedEmployees = new Map();
function toggleEmployee(e, on) { if (on) selectedEmployees.set(e.id, e.name); else selectedEmployees.delete(e.id); syncSelection(); }
function syncSelection() {
  const n = selectedEmployees.size, boxes = [...document.querySelectorAll('#employees .emp-select')];
  $('delete-selected').disabled = !n;
  $('delete-selected').lastChild.textContent = n ? `Delete selected (${n})` : 'Delete selected';
  const all = $('select-all-employees');
  all.checked = boxes.length > 0 && boxes.every(b => b.checked); all.indeterminate = !all.checked && boxes.some(b => b.checked);
}
$('select-all-employees').addEventListener('change', event => {
  for (const box of document.querySelectorAll('#employees .emp-select')) {
    box.checked = event.target.checked;
    if (box.checked) selectedEmployees.set(box.value, box.dataset.name); else selectedEmployees.delete(box.value);
  }
  syncSelection();
});
let deleteTargets = [], deleteChecks = [];
async function openDeleteDialog(targets) {
  deleteTargets = targets; deleteChecks = [];
  $('delete-dialog-title').textContent = targets.length === 1 ? `Delete ${targets[0].name}?` : `Delete ${targets.length} employees?`;
  const single = targets.length === 1;
  $('delete-confirm-label').textContent = single ? `Type the employee ID “${targets[0].id}” to confirm` : 'Type DELETE to confirm';
  $('delete-confirm').value = ''; $('delete-error').hidden = true; $('delete-submit').disabled = true;
  const box = $('delete-impact'); box.replaceChildren(h('p', {class: 'muted'}, 'Checking what each employee is linked to…'));
  openDialog($('delete-dialog'));
  const results = await Promise.all(targets.map(t => get(`/api/employees/${encodeURIComponent(t.id)}/delete-check`).then(c => ({t, c}), error => ({t, error}))));
  deleteChecks = results;
  box.replaceChildren(...results.map(({t, c, error}) => {
    if (error) return h('div', {class: 'di blocked'}, h('strong', {}, `${t.name} (${t.id})`), h('span', {class: 'why'}, error.message));
    const lines = [
      c.terminals.length ? `On ${c.terminals.length} terminal${c.terminals.length === 1 ? '' : 's'}: ${c.terminals.map(x => `${x.device_name} (user ${x.terminal_user_id})`).join(', ')}` : 'Not on any terminal',
      `${c.punches_capped ? '5,000+' : c.punches} punch${c.punches === 1 ? '' : 'es'} will become “Not linked” · ${c.operations} terminal request${c.operations === 1 ? '' : 's'} in history`];
    if (c.offline_links) lines.push(`${c.offline_links} terminal-created user record${c.offline_links === 1 ? '' : 's'} will return to “Needs review”`);
    return h('div', {class: `di${c.blocked ? ' blocked' : ''}`}, h('strong', {}, `${c.employee.name} (${c.employee.id}) · ${c.employee.site}`),
      lines.map(l => h('span', {}, l)), c.blocked ? h('span', {class: 'why'}, `Can’t delete now: ${c.blocked}`) : null);
  }));
  syncDeleteButton();
}
function deletable() { return deleteChecks.filter(r => r.c && !r.c.blocked); }
function syncDeleteButton() {
  const single = deleteTargets.length === 1, ok = deletable().length;
  const typed = $('delete-confirm').value.trim();
  $('delete-submit').disabled = !ok || (single ? typed !== deleteTargets[0].id : typed !== 'DELETE');
  $('delete-submit').textContent = ok > 1 ? `Delete ${ok} employees` : 'Delete';
}
$('delete-confirm').addEventListener('input', syncDeleteButton);
$('delete-form').addEventListener('submit', async event => {
  event.preventDefault(); if ($('delete-submit').disabled) return;
  $('delete-submit').disabled = true; $('delete-error').hidden = true;
  const done = [], failed = [];
  for (const {c} of deletable()) {
    try { await send(`/api/employees/${encodeURIComponent(c.employee.id)}/delete`, {confirm: c.employee.id}); done.push(c.employee); selectedEmployees.delete(c.employee.id); }
    catch (error) { failed.push(`${c.employee.name}: ${error.message}`); }
  }
  if (failed.length) { $('delete-error').textContent = `Not deleted — ${failed.join(' · ')}`; $('delete-error').hidden = false; }
  else $('delete-dialog').close();
  if (done.length) toast(done.length === 1 ? `${done[0].name} was deleted. Their punches are kept as “Not linked”.` : `${done.length} employees were deleted. Their punches are kept as “Not linked”.`);
  if (current.page === 'employee-editor' && done.some(e => e.id === current.id)) navigate('/employees');
  else if (current.page === 'employees') await loadEmployees();
  syncSelection();
});
$('delete-selected').addEventListener('click', () => void openDeleteDialog([...selectedEmployees].map(([id, name]) => ({id, name}))));
$('delete-employee').addEventListener('click', () => { if (current.id) void openDeleteDialog([{id: current.id, name: $('page-title').textContent}]); });

// ================================================================ EXCEL IMPORT
let excelData = null;
const XLSX_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
function openExcelImport() {
  excelData = null; $('excel-file').value = ''; $('excel-file-label').textContent = 'Choose the .xlsx file';
  $('excel-preview').hidden = true; $('excel-error').hidden = true; $('excel-apply').disabled = true; $('excel-apply').textContent = 'Import';
  openDialog($('excel-dialog'));
}
$('open-excel-import').addEventListener('click', openExcelImport);
busyButton($('excel-template'), () => download('/api/employees/import-template.xlsx', 'omnis-employee-import-template.xlsx'));
busyButton($('excel-template-existing'), () => download('/api/employees/import-template.xlsx?existing=true', 'omnis-employees.xlsx', 120000));
async function sendExcel(apply) {
  const response = await api(`/api/employees/import${apply ? '?apply=true' : ''}`, {method: 'POST', body: excelData, contentType: XLSX_TYPE, timeout: 180000});
  return response.json();
}
const ACTION_WORDS = {create: 'New', update: 'Update', unchanged: 'No change', error: 'Error'};
function renderExcel(result) {
  const t = result.totals, ready = t.created + t.updated;
  const tot = (n, label, tone) => h('div', {class: `tot ${tone}`}, h('strong', {}, n.toLocaleString('en-IN')), label);
  $('excel-totals').replaceChildren(tot(t.created, result.applied ? 'Created' : 'New employees', 'ok'), tot(t.updated, result.applied ? 'Updated' : 'Updates', 'info'),
    tot(t.unchanged, 'No change', ''), tot(t.errors, result.applied ? 'Not imported' : 'Rows with errors', t.errors ? 'bad' : ''));
  const issues = result.rows.filter(r => r.action === 'error'), changes = result.rows.filter(r => ['create', 'update'].includes(r.action));
  const box = $('excel-issues'); box.replaceChildren();
  if (issues.length) box.append(h('p', {}, h('strong', {}, `Fix these rows in Excel${result.applied ? ' and upload again' : ''} — they will be skipped:`)),
    h('div', {class: 'import-list'}, h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, 'Row'), h('th', {}, 'Employee ID'), h('th', {}, 'Problem'))),
      h('tbody', {}, issues.slice(0, 300).map(r => h('tr', {}, h('td', {}, r.row), h('td', {}, r.employee_id || '—'), h('td', {class: 'bad'}, r.errors.join(' · '))))))));
  if (changes.length && !result.applied) box.append(h('p', {}, h('strong', {}, 'Will be saved:')),
    h('div', {class: 'import-list'}, h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, 'Row'), h('th', {}, ''), h('th', {}, 'Employee'), h('th', {}, 'Group'), h('th', {}, 'Sites'), h('th', {}, 'Changes'))),
      h('tbody', {}, changes.slice(0, 300).map(r => h('tr', {}, h('td', {}, r.row), h('td', {}, pill(ACTION_WORDS[r.action], r.action === 'create' ? 'ok' : 'info')),
        h('td', {}, `${r.name} (${r.employee_id})`), h('td', {}, GROUP_WORDS[r.group] || ''), h('td', {}, r.sites.join(', ')),
        h('td', {}, r.action === 'update' ? r.changes.join(', ') : (r.active ? '' : 'inactive'))))))));
  $('excel-preview').hidden = false;
  $('excel-apply').disabled = result.applied || !ready;
  $('excel-apply').textContent = result.applied ? 'Imported' : ready ? `Import ${ready.toLocaleString('en-IN')} employee${ready === 1 ? '' : 's'}${t.errors ? ` (skip ${t.errors})` : ''}` : 'Nothing to import';
}
async function previewExcel(file) {
  $('excel-error').hidden = true; $('excel-preview').hidden = true; $('excel-apply').disabled = true;
  if (!file) return;
  if (!/\.xlsx$/i.test(file.name)) { $('excel-error').textContent = 'Choose an Excel .xlsx file (use the Omnis template).'; $('excel-error').hidden = false; return; }
  if (file.size > 5 * 1024 * 1024) { $('excel-error').textContent = 'The file is larger than 5 MB.'; $('excel-error').hidden = false; return; }
  $('excel-file-label').textContent = `${file.name} — checking…`;
  try {
    excelData = await file.arrayBuffer();
    renderExcel(await sendExcel(false));
    $('excel-file-label').textContent = `${file.name} — checked. Choose another file to replace it.`;
  } catch (error) { excelData = null; $('excel-file-label').textContent = 'Choose the .xlsx file'; $('excel-error').textContent = error.message; $('excel-error').hidden = false; }
}
$('excel-file').addEventListener('change', event => void previewExcel(event.target.files[0]));
for (const type of ['dragover', 'dragleave', 'drop']) $('excel-drop').addEventListener(type, event => {
  event.preventDefault(); $('excel-drop').classList.toggle('over', type === 'dragover');
  if (type === 'drop') void previewExcel(event.dataTransfer.files[0]);
});
busyButton($('excel-apply'), async () => {
  if (!excelData) return;
  const result = await sendExcel(true);
  renderExcel(result);
  const t = result.totals;
  toast(`Import finished: ${t.created} created, ${t.updated} updated${t.errors ? `, ${t.errors} skipped` : ''}.`);
  siteOptionsLoaded = false; reportOptionsLoaded = false;
  if (current.page === 'employees') await loadEmployees();
});

void boot();
