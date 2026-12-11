/**
 * spot-bg.js — 一景一底：按当前景点切换背景纹样（交叉淡入）
 * ---------------------------------------------------------------------------
 * 用法：
 *   import { createSpotBackground } from './spot-bg.js';
 *   const spotBg = createSpotBackground();      // 默认挂到 body，垫在 3D 画布下面
 *   spotBg.set('bhc');                          // 切到「大唐不夜城」
 *   spotBg.reset();                             // 回到默认底
 *
 * 依赖：App/xian-guide/bg/*.webp（五张底图）
 * 说明：会把 #scene 的 z-index 提到 1，自己待在 0，所以不需要改你们现有 CSS。
 */

const SPOTS = {
  zhonglou: { file: '1-zhonglou.webp', name: '钟楼' },
  shxbm:    { file: '2-shxbm.webp',    name: '陕西历史博物馆' },
  dayanta:  { file: '3-dayanta.webp',  name: '大雁塔' },
  bhc:      { file: '4-bhc.webp',      name: '大唐不夜城' },
  mixc:     { file: '5-mixc.webp',     name: '万象城' }
};

const STYLE = `
.spot-bg {
  position: fixed;
  inset: 0;
  z-index: 0;
  pointer-events: none;
  background: #0b1437;
  overflow: hidden;
}
.spot-bg__layer {
  position: absolute;
  inset: 0;
  background-position: center bottom;
  background-repeat: no-repeat;
  background-size: cover;
  opacity: 0;
  transition: opacity .75s ease;
  will-change: opacity;
}
.spot-bg__layer.is-on { opacity: 1; }
/* 画面中央压暗一点，让 3D 建筑从底图里"跳"出来 */
.spot-bg::after {
  content: "";
  position: absolute;
  inset: 0;
  pointer-events: none;
  background:
    radial-gradient(52% 46% at 62% 55%, rgba(4, 8, 18, .58) 0%, rgba(4, 8, 18, .30) 48%, rgba(4, 8, 18, 0) 74%),
    linear-gradient(to bottom, rgba(4, 8, 18, .30), rgba(4, 8, 18, 0) 24%),
    linear-gradient(to top, rgba(4, 8, 18, .58), rgba(4, 8, 18, 0) 20%);
}
@media (prefers-reduced-motion: reduce) {
  .spot-bg__layer { transition: none; }
}
`;

export function createSpotBackground(opts = {}) {
  const {
    base = './bg/',
    defaultSpot = 'zhonglou',
    fade = 750,
    preload = true,
    canvas = document.getElementById('scene'),
    mount = document.body
  } = opts;

  // --- 样式（只注入一次）
  if (!document.getElementById('spot-bg-style')) {
    const st = document.createElement('style');
    st.id = 'spot-bg-style';
    st.textContent = STYLE;
    document.head.appendChild(st);
  }

  // --- DOM：两层交替，做交叉淡入
  const wrap = document.createElement('div');
  wrap.className = 'spot-bg';
  wrap.setAttribute('aria-hidden', 'true');
  const layers = [document.createElement('div'), document.createElement('div')];
  layers.forEach((l) => { l.className = 'spot-bg__layer'; wrap.appendChild(l); });
  mount.insertBefore(wrap, mount.firstChild);

  // 画布抬到背景之上
  if (canvas) canvas.style.zIndex = '1';

  let front = 0;            // 当前显示的层
  let current = null;
  const cache = new Map();  // id -> HTMLImageElement

  function url(id) { return base + SPOTS[id].file; }

  function load(id) {
    if (cache.has(id)) return cache.get(id);
    const img = new Image();
    img.src = url(id);
    cache.set(id, img);
    return img;
  }

  function paint(id) {
    const next = layers[1 - front];
    next.style.backgroundImage = `url("${url(id)}")`;
    // 先强制一次样式，保证过渡生效
    void next.offsetWidth;
    next.classList.add('is-on');
    layers[front].classList.remove('is-on');
    front = 1 - front;
    current = id;
    document.body.dataset.spot = id;
  }

  function set(id) {
    if (!SPOTS[id] || id === current) return;
    const img = load(id);
    if (img.complete && img.naturalWidth) {
      paint(id);
    } else {
      img.decode?.().then(() => paint(id)).catch(() => { /* 静默失败，保留当前底 */ });
    }
  }

  function reset() { set(defaultSpot); }

  // --- 首屏：先把默认底放上，再空闲预载其余
  const first = load(defaultSpot);
  const show = () => {
    const l = layers[0];
    l.style.backgroundImage = `url("${url(defaultSpot)}")`;
    void l.offsetWidth;
    l.classList.add('is-on');
    front = 0;
    current = defaultSpot;
    document.body.dataset.spot = defaultSpot;
  };
  if (first.complete && first.naturalWidth) {
    show();
  } else {
    first.addEventListener('load', show, { once: true });
    first.addEventListener('error', show, { once: true }); // 加载失败也先占位
  }

  if (preload) {
    const idle = window.requestIdleCallback || ((fn) => setTimeout(fn, 1200));
    idle(() => {
      Object.keys(SPOTS).forEach((id) => { if (id !== defaultSpot) load(id); });
    });
  }

  const api = {
    set,
    reset,
    get current() { return current; },
    get spots() { return Object.keys(SPOTS); },
    /** 元素引用，方便调试 */
    element: wrap
  };

  if (typeof window !== 'undefined') window.__spotBg = api;
  return api;
}
