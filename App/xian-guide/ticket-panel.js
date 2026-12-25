// ===================== 票务预约 · 预算估算面板 =====================
import { TICKETS, TICKET_TYPES, ticketOf, ticketSubtotal, fmtMoney } from './tickets.js?v=1';

let panel = null;
let spots = [];
const counts = { adult: 2, student: 0, child: 0, senior: 0 };

function moneyLabel(t, key) {
  const v = t[key];
  if (v === 0) return '免票';
  return '¥' + v;
}

function buildPanel() {
  panel = document.createElement('div');
  panel.className = 'ticket-panel';
  panel.innerHTML =
    '<div class="tp-hd"><b>🎫 票务 · 预算估算</b><button class="tp-close" type="button" aria-label="收起">✕</button></div>' +
    '<div class="tp-counts"></div>' +
    '<div class="tp-list"></div>' +
    '<div class="tp-foot"><span class="tp-total-label">预估门票合计</span><span class="tp-total">¥0</span></div>' +
    '<div class="tp-note">票价为参考价，优待政策、开放时间以景区官方当日公示为准。</div>';
  document.body.appendChild(panel);

  panel.querySelector('.tp-close').onclick = () => clear();
}

function renderCounts() {
  const box = panel.querySelector('.tp-counts');
  box.innerHTML = TICKET_TYPES.map((ty) =>
    '<div class="tp-count">' +
      '<span class="tp-count-label">' + ty.label + '</span>' +
      '<span class="tp-stepper">' +
        '<button type="button" data-act="dec" data-key="' + ty.key + '">−</button>' +
        '<b class="tp-num">' + counts[ty.key] + '</b>' +
        '<button type="button" data-act="inc" data-key="' + ty.key + '">＋</button>' +
      '</span>' +
    '</div>'
  ).join('');
  box.querySelectorAll('button').forEach((b) => {
    b.onclick = () => {
      const key = b.dataset.key;
      const d = b.dataset.act === 'inc' ? 1 : -1;
      counts[key] = Math.max(0, Math.min(9, counts[key] + d));
      render();
    };
  });
}

function ticketRow(s) {
  const t = ticketOf(s.id);
  if (!t) return '';
  const sub = ticketSubtotal(t, counts);
  const priceBits = TICKET_TYPES
    .map((ty) => '<span>' + ty.label + ' ' + moneyLabel(t, ty.key) + '</span>')
    .join('');
  const kindTag = t.kind === 'ticket' ? '<i class="tp-kind k-ticket">收费</i>'
    : t.kind === 'free' ? '<i class="tp-kind k-free">免费</i>'
    : '<i class="tp-kind k-hub">枢纽/校园</i>';
  const subHtml = t.kind === 'ticket'
    ? '<span class="tp-sub">' + fmtMoney(sub) + '</span>'
    : '<span class="tp-sub free">免费</span>';
  return '<div class="tp-row">' +
    '<div class="tp-row-hd"><b>' + s.name + '</b>' + kindTag + subHtml + '</div>' +
    '<div class="tp-price">' + priceBits + '</div>' +
    '<div class="tp-book">📌 ' + t.book + ' · ' + t.channel + '</div>' +
    (t.note ? '<div class="tp-note-row">' + t.note + '</div>' : '') +
  '</div>';
}

function render() {
  if (!panel) buildPanel();
  renderCounts();
  const list = panel.querySelector('.tp-list');
  list.innerHTML = spots.map(ticketRow).join('') || '<div class="tp-empty">路线生成后，这里列出各景点票务与预算。</div>';

  const total = spots.reduce((sum, s) => sum + ticketSubtotal(ticketOf(s.id), counts), 0);
  panel.querySelector('.tp-total').textContent = fmtMoney(total);
  const people = counts.adult + counts.student + counts.child + counts.senior;
  panel.querySelector('.tp-total-label').textContent = '预估门票合计 · ' + people + ' 人';
  panel.classList.add('show');
}

function renderSpots(spotList) {
  spots = (spotList || []).map((s) => ({ id: s.id, name: s.name }));
  render();
}

function clear() {
  spots = [];
  if (panel) panel.classList.remove('show');
}

export function initTicketPanel() {
  buildPanel();
  window.__ticketPanel = { render: renderSpots, clear };
}
