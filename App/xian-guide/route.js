// ===================== 规划路线 · 地铁路线导览 =====================
// 用法：在 3D 沙盘地址后加 route 参数，例如
//   http://127.0.0.1:8999/?route=钟楼,陕西历史博物馆,大雁塔,大唐不夜城
// 智能行程规划（planner_ui.py）生成行程后会自动给出带路线参数的链接。
import * as THREE from 'three';
import { LANDMARKS } from './data.js?v=9';
import { EXTRA_SPOTS, METRO_LINES, BOUNDS, U } from './city.js?v=61';

/* 规划/口语里常见的叫法 -> 沙盘景点 id */
const ALIASES = [
  ['zhonglou', ['钟楼', '钟鼓楼', '市中心']],
  ['gulou', ['鼓楼']],
  ['shxbm', ['陕西历史博物馆', '陕历博', '省博', '历史博物馆']],
  ['dayanta', ['大雁塔', '大慈恩寺', '大雁塔北广场', '音乐喷泉']],
  ['bhc', ['大唐不夜城', '不夜城']],
  ['mixc', ['万象城', '电视塔', '生命之树']],
  ['shuyuanmen', ['书院门', '碑林', '碑林博物馆']],
  ['guangrensi', ['广仁寺']],
  ['xiaoyanta', ['小雁塔', '西安博物院', '荐福寺']],
  ['chenghuang', ['城隍庙', '都城隍庙']],
  ['qingzhensi', ['化觉巷清真大寺', '清真大寺', '清真寺']],
  ['nwu', ['西北大学', '西大']],
  ['xb', ['西安北站', '北站', '北客站', '高铁站']],
  ['rail', ['西安火车站', '火车站', '老火车站', '东站']],
  ['airport', ['咸阳机场', '西安咸阳机场', '咸阳国际机场', '国际机场', '机场']],
  ['yongningmen', ['永宁门', '南门', '南门城墙', '西安城墙', '明城墙', '西安明城墙', '城墙']],
  ['daminggong', ['大明宫', '大明宫遗址', '大明宫国家遗址公园']],
  ['furongyuan', ['大唐芙蓉园', '芙蓉园']],
  ['yongxingfang', ['永兴坊']],
  ['xingshansi', ['大兴善寺', '兴善寺']],
  ['qinglongsi', ['青龙寺']],
  ['xingqinggong', ['兴庆宫', '兴庆宫公园']],
  ['qujiangchi', ['曲江池', '曲江遗址公园', '曲江']],
  ['huiminjie', ['回民街', '北院门', '回坊']],
  ['bingmayong', ['兵马俑', '秦始皇兵马俑', '秦始皇帝陵']],
  ['huaqingchi', ['华清宫', '华清池', '骊山']],
];

function resolveSpot(query) {
  const q = (query || '').trim();
  if (!q) return null;
  // 1) 精确匹配优先（避免“鼓楼”被“钟鼓楼”抢先命中）
  let hit = ALIASES.find(([id, names]) => q === id || names.some((n) => q === n));
  // 2) 查询串包含别名（如“大雁塔（大慈恩寺）”“大唐不夜城步行街”）
  if (!hit) hit = ALIASES.find(([, names]) => names.some((n) => q.includes(n)));
  // 3) 别名包含查询串（短名称模糊兜底）
  if (!hit && q.length >= 2) hit = ALIASES.find(([, names]) => names.some((n) => n.includes(q)));
  if (!hit) return null;
  const id = hit[0];
  const d = LANDMARKS.find((x) => x.id === id) || EXTRA_SPOTS.find((x) => x.id === id);
  return { id, name: d ? d.name : q };
}

/* 直接按景点 id 解析（清单勾选生成路线用） */
function resolveById(id) {
  const d = LANDMARKS.find((x) => x.id === id) || EXTRA_SPOTS.find((x) => x.id === id);
  return d ? { id, name: d.name } : null;
}

/* ===================== 地铁线网：站点坐标 / 换乘 BFS ===================== */
const _rad = (d) => (d * Math.PI) / 180;
const _midLat = (BOUNDS.north + BOUNDS.south) / 2;
const _Wmet = (BOUNDS.east - BOUNDS.west) * 111320 * Math.cos(_rad(_midLat));
const _Dmet = (BOUNDS.north - BOUNDS.south) * 111320;
const _PW = _Wmet / U, _PD = _Dmet / U;
function _projectLocal(lat, lon) {
  const x = ((lon - BOUNDS.west) / (BOUNDS.east - BOUNDS.west) - 0.5) * _PW;
  const z = ((BOUNDS.north - lat) / (BOUNDS.north - BOUNDS.south) - 0.5) * _PD;
  return { x, z };
}

const stationMap = new Map();
METRO_LINES.forEach((ln) => {
  ln.stops.forEach(([nm, la, lo, inter]) => {
    let st = stationMap.get(nm);
    if (!st) {
      st = { name: nm, lat: la, lon: lo, lines: [], inter: !!inter };
      const p = _projectLocal(la, lo);
      st.x = p.x; st.z = p.z;
      stationMap.set(nm, st);
    }
    st.lines.push({ id: ln.id, name: ln.name, color: ln.color });
  });
});

// 景点 → 最近/同名地铁站（站名须在上方线网内；无地铁覆盖的留空，走步行接驳）
const SPOT_METRO = {
  zhonglou: '钟楼', gulou: '钟楼', huiminjie: '钟楼', shuyuanmen: '钟楼', qingzhensi: '钟楼',
  shxbm: '小寨', dayanta: '大雁塔', bhc: '大雁塔',
  mixc: '电视塔', xiaoyanta: '南稍门', chenghuang: '广济街', yongningmen: '永宁门',
  furongyuan: '大唐芙蓉园', qinglongsi: '青龙寺', xingshansi: '吉祥村',
  qujiangchi: '曲江池西', yongxingfang: '大差市',
  guangrensi: '尚武门', daminggong: '安远门', xingqinggong: '和平门',
};

// 线网邻接表（同线相邻站相连，同名站天然换乘）
const _adj = new Map();
const _link = (a, b) => {
  if (a === b) return;
  if (!_adj.has(a)) _adj.set(a, new Set());
  if (!_adj.has(b)) _adj.set(b, new Set());
  _adj.get(a).add(b); _adj.get(b).add(a);
};
METRO_LINES.forEach((ln) => {
  for (let i = 0; i < ln.stops.length - 1; i++) _link(ln.stops[i][0], ln.stops[i + 1][0]);
});

function bfsStationPath(from, to) {
  if (!stationMap.has(from) || !stationMap.has(to)) return null;
  if (from === to) return [from];
  const prev = new Map(); const seen = new Set([from]); const q = [from];
  while (q.length) {
    const c = q.shift();
    if (c === to) break;
    (_adj.get(c) || []).forEach((n) => {
      if (!seen.has(n)) { seen.add(n); prev.set(n, c); q.push(n); }
    });
  }
  if (!seen.has(to)) return null;
  const path = [to];
  while (path[0] !== from) path.unshift(prev.get(path[0]));
  return path;
}

function _lineBetween(a, b) {
  const stA = stationMap.get(a), stB = stationMap.get(b);
  if (!stA || !stB) return null;
  const la = stA.lines.map((l) => l.id), lb = stB.lines.map((l) => l.id);
  const id = la.find((x) => lb.includes(x));
  return stA.lines.find((l) => l.id === id) || null;
}

// 相邻景点间的地铁出行方案
function metroLeg(aId, bId) {
  const aS = SPOT_METRO[aId], bS = SPOT_METRO[bId];
  if (!aS || !bS) return { type: 'walk', text: '地铁不便直达，建议步行或打车接驳' };
  if (aS === bS) return { type: 'walk', text: '两景点相邻，步行可达' };
  const path = bfsStationPath(aS, bS);
  if (!path) return { type: 'walk', text: '地铁不便直达，建议步行或打车接驳' };
  if (path.length === 1) {
    const line = stationMap.get(aS).lines[0];
    return { type: 'ride', segments: [{ line, from: aS, to: bS }] };
  }
  const segments = [];
  let curLine = _lineBetween(path[0], path[1]);
  let segFrom = path[0];
  for (let i = 1; i < path.length - 1; i++) {
    const nextLine = _lineBetween(path[i], path[i + 1]);
    if (nextLine && curLine && nextLine.id !== curLine.id) {
      segments.push({ line: curLine, from: segFrom, to: path[i] });
      segFrom = path[i]; curLine = nextLine;
    }
  }
  segments.push({ line: curLine, from: segFrom, to: path[path.length - 1] });
  return { type: 'ride', segments };
}

// 路线卡片里的地铁出行方案（HTML 字符串）
function metroLegHTML(spots) {
  if (spots.length < 2) return '';
  const legs = [];
  let prevEnd = null, prevLineId = null;
  for (let i = 0; i < spots.length - 1; i++) {
    const leg = metroLeg(spots[i].id, spots[i + 1].id);
    const head = (i + 1) + '. ' + spots[i].name + ' → ' + spots[i + 1].name;
    let inner = '';
    if (leg.type === 'walk') {
      inner = '<div class="rc-leg-walk">🚶 ' + leg.text + '</div>';
    } else {
      inner = leg.segments.map((seg, k) => {
        const c = '#' + seg.line.color.toString(16).padStart(6, '0');
        let transfer = k > 0 ? '<span class="rc-transfer">⇄ ' + seg.from + ' 换乘 · </span>' : '';
        if (k === 0 && prevEnd === seg.from && prevLineId && seg.line.id !== prevLineId) {
          transfer = '<span class="rc-transfer">⇄ ' + seg.from + ' 换乘 · </span>';
        }
        return '<div class="rc-line"><i style="background:' + c + '"></i>' +
          transfer + seg.line.name + ' ' + seg.from + ' → ' + seg.to + '</div>';
      }).join('');
    }
    legs.push('<div class="rc-leg"><div class="rc-leg-head">' + head + '</div>' + inner + '</div>');
    if (leg.type === 'ride') {
      const last = leg.segments[leg.segments.length - 1];
      prevEnd = last.to; prevLineId = last.line.id;
    } else {
      prevEnd = null; prevLineId = null;
    }
  }
  return '<div class="rc-metro"><div class="rc-metro-title">🚇 地铁出行方案</div>' + legs.join('') + '</div>';
}

/* 序号 + 名称的悬浮标签（Canvas Sprite，免 DOM 投影同步） */
function makeLabel(text) {
  const cv = document.createElement('canvas');
  const ctx = cv.getContext('2d');
  const font = 'bold 44px "Microsoft YaHei", sans-serif';
  ctx.font = font;
  const w = Math.ceil(ctx.measureText(text).width) + 56;
  cv.width = w; cv.height = 88;
  const c = cv.getContext('2d');
  const r = 22;
  c.beginPath();
  c.moveTo(r, 4); c.lineTo(w - r, 4); c.arcTo(w - 4, 4, w - 4, r, r);
  c.lineTo(w - 4, 84 - r); c.arcTo(w - 4, 84, w - r, 84, r);
  c.lineTo(r, 84); c.arcTo(4, 84, 4, 84 - r, r);
  c.lineTo(4, r); c.arcTo(4, 4, r, 4, r);
  c.closePath();
  c.fillStyle = 'rgba(46,32,6,0.88)';
  c.fill();
  c.lineWidth = 3; c.strokeStyle = '#ffd76a'; c.stroke();
  c.font = font; c.fillStyle = '#ffd76a';
  c.textAlign = 'center'; c.textBaseline = 'middle';
  c.fillText(text, w / 2, 46);
  const tex = new THREE.CanvasTexture(cv);
  tex.colorSpace = THREE.SRGBColorSpace;
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, depthTest: false }));
  sp.scale.set(w / 88 * 6.5, 6.5, 1);
  sp.renderOrder = 999;
  return sp;
}

/* 地铁线路标签：线路色底 + 线路名，挂在对应换乘段上方 */
function makeLineLabel(name, color) {
  const font = 'bold 38px "Microsoft YaHei", sans-serif';
  const cv = document.createElement('canvas');
  let ctx = cv.getContext('2d');
  ctx.font = font;
  const w = Math.ceil(ctx.measureText(name).width) + 42;
  const h = 70;
  cv.width = w; cv.height = h;
  const c = cv.getContext('2d');
  const r = 15;
  c.beginPath();
  c.moveTo(r, 4); c.lineTo(w - r, 4); c.arcTo(w - 4, 4, w - 4, r, r);
  c.lineTo(w - 4, h - r); c.arcTo(w - 4, h, w - r, h, r);
  c.lineTo(r, h); c.arcTo(4, h, 4, h - r, r); c.lineTo(4, r); c.arcTo(4, 4, r, 4, r);
  c.closePath();
  const hex = '#' + color.toString(16).padStart(6, '0');
  c.fillStyle = hex; c.fill();
  c.lineWidth = 3; c.strokeStyle = 'rgba(255,255,255,.92)'; c.stroke();
  c.font = font; c.fillStyle = '#fff'; c.textAlign = 'center'; c.textBaseline = 'middle';
  c.fillText(name, w / 2, h / 2 + 1);
  const tex = new THREE.CanvasTexture(cv);
  tex.colorSpace = THREE.SRGBColorSpace;
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, depthTest: false }));
  sp.scale.set(w / 70 * 4.3, 4.3, 1);
  sp.renderOrder = 999;
  return sp;
}

/* 沿路线行走的导览小人（基础几何体拼装，脚底为组原点） */
function buildGuide() {
  const g = new THREE.Group();
  const std = (color, rough = 0.85, metal = 0.05) =>
    new THREE.MeshStandardMaterial({ color, roughness: rough, metalness: metal });
  const skin = std(0xf0c9a0);
  const shirt = std(0x2563a8, 0.8);
  const pants = std(0x33383f, 0.9);
  const cap = std(0xd8412f, 0.7);

  // 贴地影子
  const shadow = new THREE.Mesh(
    new THREE.CircleGeometry(0.46, 20),
    new THREE.MeshBasicMaterial({ color: 0x000000, transparent: true, opacity: 0.22, depthWrite: false })
  );
  shadow.rotation.x = -Math.PI / 2;
  shadow.position.y = 0.02;
  g.add(shadow);

  // 腿
  const legGeo = new THREE.CylinderGeometry(0.15, 0.17, 0.85, 10);
  const legL = new THREE.Mesh(legGeo, pants); legL.position.set(-0.17, 0.425, 0);
  const legR = new THREE.Mesh(legGeo, pants); legR.position.set(0.17, 0.425, 0);
  g.add(legL, legR);

  // 身体
  const torso = new THREE.Mesh(new THREE.CylinderGeometry(0.34, 0.4, 1.15, 14), shirt);
  torso.position.y = 1.42;
  g.add(torso);

  // 手臂
  const armGeo = new THREE.CylinderGeometry(0.1, 0.1, 0.8, 10);
  const armL = new THREE.Mesh(armGeo, shirt); armL.position.set(-0.44, 1.45, 0);
  const armR = new THREE.Mesh(armGeo, shirt); armR.position.set(0.44, 1.45, 0);
  g.add(armL, armR);

  // 头
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.32, 18, 14), skin);
  head.position.y = 2.32;
  g.add(head);

  // 帽子
  const hat = new THREE.Mesh(new THREE.CylinderGeometry(0.3, 0.32, 0.2, 18), cap);
  hat.position.y = 2.56;
  g.add(hat);
  const hatTop = new THREE.Mesh(new THREE.SphereGeometry(0.3, 18, 10, 0, Math.PI * 2, 0, Math.PI / 2), cap);
  hatTop.position.y = 2.56;
  g.add(hatTop);

  g.userData.parts = { legL, legR, armL, armR };
  return g;
}

export function initRoute(sb) {
  let group = null;      // 路线整体（导览轨 + 光点 + 标签）
  let curve = null;
  let pulses = [];
  let guide = null;      // 沿路线行走的导览小人
  let guideStart = 0;
  let rafId = 0;
  let card = null;

  function clearRoute(keepUrl = false) {
    if (window.__ticketPanel) window.__ticketPanel.clear();
    if (group) {
      sb.scene.remove(group);
      group.traverse((o) => {
        if (o.geometry) o.geometry.dispose();
        if (o.material) {
          if (o.material.map) o.material.map.dispose();
          o.material.dispose();
        }
      });
    }
    group = null; curve = null; pulses = [];
    guide = null; guideStart = 0;
    cancelAnimationFrame(rafId);
    if (card) { card.remove(); card = null; }
    if (!keepUrl) {
      try {
        const u = new URL(location.href);
        u.searchParams.delete('route');
        history.replaceState(null, '', u);
      } catch (e) { /* 忽略 */ }
    }
  }

  function showRoute(names) {
    clearRoute(true);   // 只清理旧路线对象，保留 URL 上的 route 参数（刷新后仍能复现路线）
    const wEl = document.getElementById('welcomeTip');
    if (wEl) wEl.classList.add('gone');
    const spots = [];
    const skipped = [];
    const seen = new Set();
    names.forEach((raw) => {
      const s = resolveById(raw) || resolveSpot(raw);
      if (s && sb.getSpotPos(s.id)) {
        // 同一景点只保留一次（如“大雁塔”和“大雁塔北广场”都指向大雁塔）
        if (!seen.has(s.id)) { seen.add(s.id); spots.push(s); }
      } else if ((raw || '').trim()) skipped.push(raw.trim());
    });
    if (!spots.length) return;

    /* 把行程写入 URL：分享链接自带路线，刷新也能复现 */
    try {
      const u = new URL(location.href);
      u.searchParams.set('route', spots.map((s) => s.name).join(','));
      history.replaceState(null, '', u);
    } catch (e) { /* 忽略 */ }

    group = new THREE.Group();
    group.name = 'plan-route';
    const pts = spots.map((s) => {
      const p = sb.getSpotPos(s.id);
      return new THREE.Vector3(p.x, 2.4, p.z);
    });
    // 曲线拐点：相邻景点先走到地铁站，沿地铁线串联到下一站
    const curvePts = [];
    const pushPt = (v) => {
      const last = curvePts[curvePts.length - 1];
      if (last && last.distanceToSquared(v) < 0.04) return; // 相邻同站去重
      curvePts.push(v);
    };
    spots.forEach((s, i) => {
      const p = sb.getSpotPos(s.id);
      pushPt(new THREE.Vector3(p.x, 2.4, p.z));
      // 相邻景点间：沿地铁线网途经全部中间站，路线贴近地铁走向
      const next = spots[i + 1];
      if (next) {
        const aS = SPOT_METRO[s.id], bS = SPOT_METRO[next.id];
        if (aS && bS && aS !== bS) {
          const path = bfsStationPath(aS, bS);
          if (path && path.length > 1) {
            path.forEach((sn) => {
              const st = stationMap.get(sn);
              if (st) pushPt(new THREE.Vector3(st.x, 2.4, st.z));
            });
          }
        }
      }
    });

    /* 每站：金色圆珠 + 序号标签 */
    spots.forEach((s, i) => {
      const bead = new THREE.Mesh(
        new THREE.SphereGeometry(0.95, 20, 16),
        new THREE.MeshBasicMaterial({ color: 0xffd76a })
      );
      bead.position.copy(pts[i]);
      group.add(bead);
      const halo = new THREE.Mesh(
        new THREE.SphereGeometry(1.8, 20, 16),
        new THREE.MeshBasicMaterial({ color: 0xffc23e, transparent: true, opacity: 0.3, depthWrite: false })
      );
      halo.position.copy(pts[i]);
      group.add(halo);
      const label = makeLabel((i + 1) + ' · ' + s.name);
      label.position.set(pts[i].x, pts[i].y + 5.6, pts[i].z);
      group.add(label);
    });

    /* 地铁线路标注：每段地铁在其中点上方挂线路号 */
    for (let i = 0; i < spots.length - 1; i++) {
      const leg = metroLeg(spots[i].id, spots[i + 1].id);
      if (leg.type !== 'ride') continue;
      leg.segments.forEach((seg) => {
        const a = stationMap.get(seg.from), b = stationMap.get(seg.to);
        if (!a || !b) return;
        const lab = makeLineLabel(seg.line.name, seg.line.color);
        lab.position.set((a.x + b.x) / 2, 4.9, (a.z + b.z) / 2);
        group.add(lab);
      });
    }

    /* 导览轨：按地铁线路分段上色，换乘处切色；景点接驳段用金色 */
    curve = new THREE.CatmullRomCurve3(curvePts, false, 'centripetal', 0.6);
    const RAIL_GOLD = 0xffb52e;
    const addRail = (arr, color) => {
      if (arr.length < 2) return;
      const c = new THREE.CatmullRomCurve3(arr, false, 'centripetal', 0.6);
      const segs = Math.max(40, arr.length * 30);
      const glow = new THREE.Mesh(new THREE.TubeGeometry(c, segs, 1.2, 8, false),
        new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.22, depthWrite: false }));
      const core = new THREE.Mesh(new THREE.TubeGeometry(c, segs, 0.5, 8, false),
        new THREE.MeshBasicMaterial({ color }));
      group.add(glow, core);
    };
    const stVec = (st) => new THREE.Vector3(st.x, 2.4, st.z);
    for (let i = 1; i < spots.length; i++) {
      const prev = spots[i - 1], cur = spots[i];
      const pPrev = sb.getSpotPos(prev.id), pCur = sb.getSpotPos(cur.id);
      const leg = metroLeg(prev.id, cur.id);
      if (leg.type === 'ride') {
        const segs = leg.segments;
        const first = stationMap.get(segs[0].from);
        const last = stationMap.get(segs[segs.length - 1].to);
        if (first) addRail([new THREE.Vector3(pPrev.x, 2.4, pPrev.z), stVec(first)], RAIL_GOLD);
        segs.forEach((seg) => {
          const st1 = stationMap.get(seg.from), st2 = stationMap.get(seg.to);
          if (st1 && st2) addRail([stVec(st1), stVec(st2)], seg.line.color);
        });
        if (last) addRail([stVec(last), new THREE.Vector3(pCur.x, 2.4, pCur.z)], RAIL_GOLD);
      } else {
        addRail([new THREE.Vector3(pPrev.x, 2.4, pPrev.z), new THREE.Vector3(pCur.x, 2.4, pCur.z)], RAIL_GOLD);
      }
    }

      /* 流动光点：三颗金珠沿路线循环，带光晕 */
      for (let i = 0; i < 3; i++) {
        const p = new THREE.Group();
        const ball = new THREE.Mesh(
          new THREE.SphereGeometry(0.9, 16, 12),
          new THREE.MeshBasicMaterial({ color: 0xfff2c0 })
        );
        const aura = new THREE.Mesh(
          new THREE.SphereGeometry(1.9, 16, 12),
          new THREE.MeshBasicMaterial({ color: 0xffc23e, transparent: true, opacity: 0.4, depthWrite: false })
        );
        p.add(ball); p.add(aura);
        group.add(p);
        pulses.push({ obj: p, offset: i / 3 });
      }

      /* 导览小人：沿路线从起点走到终点 */
      guide = buildGuide();
      guideStart = performance.now();
      group.add(guide);
    sb.scene.add(group);

    /* 路线说明卡片（结构样式见 style.css .route-card） */
    card = document.createElement('div');
    card.className = 'route-card';
    const title = document.createElement('div');
    title.className = 'rc-title';
    title.textContent = '🧭 规划路线 · 地铁路线导览';
    const body = document.createElement('div');
    body.className = 'rc-body';
    body.innerHTML = spots.map((s, i) => {
      const badge = i === 0 ? '起点' : (i === spots.length - 1 ? '终点' : '');
      return '<div class="rc-node' + (i === 0 ? ' rc-start' : i === spots.length - 1 ? ' rc-end' : '') + '">' +
        '<span class="rc-idx">' + (i + 1) + '</span>' +
        '<span class="rc-name">' + s.name + '</span>' +
        (badge ? '<span class="rc-badge">' + badge + '</span>' : '') +
      '</div>';
    }).join('');
    card.appendChild(title); card.appendChild(body);
    const metroWrap = document.createElement('div');
    metroWrap.innerHTML = metroLegHTML(spots);
    if (metroWrap.firstChild) body.appendChild(metroWrap.firstChild);
    if (skipped.length) {
      const tip = document.createElement('div');
      tip.className = 'rc-tip';
      tip.textContent = '（沙盘暂无点位，已跳过：' + skipped.join('、') + '）';
      card.appendChild(tip);
    }
    const close = document.createElement('button');
    close.textContent = '✕ 清除路线';
    close.className = 'rc-close';
    close.onclick = () => clearRoute();
    const actions = document.createElement('div');
    actions.className = 'rc-actions';
    const share = document.createElement('button');
    share.textContent = '🔗 分享';
    share.className = 'rc-share';
    share.onclick = async () => {
      const url = location.href;
      let ok = false;
      try { await navigator.clipboard.writeText(url); ok = true; }
      catch (e) {
        const ta = document.createElement('textarea');
        ta.value = url; document.body.appendChild(ta); ta.select();
        try { ok = document.execCommand('copy'); } catch (_) {}
        ta.remove();
      }
      share.textContent = ok ? '✓ 已复制链接' : '复制失败，手动复制地址栏';
      setTimeout(() => { share.textContent = '🔗 分享'; }, 1600);
    };
    actions.appendChild(share); actions.appendChild(close);
    card.appendChild(actions);
    document.body.appendChild(card);

    if (window.__ticketPanel) window.__ticketPanel.render(spots);

    /* 动画：光点流动 + 标签呼吸 */
    const t0 = performance.now();
    function animate() {
      rafId = requestAnimationFrame(animate);
      if (!group) return;
      const t = (performance.now() - t0) / 1000;
      if (curve) {
        pulses.forEach((p) => {
          const u = (t / 14 + p.offset) % 1;
          p.obj.position.copy(curve.getPointAt(u));
          const s = 1 + 0.18 * Math.sin(t * 6 + p.offset * 6.28);
          p.obj.scale.setScalar(s);
        });
      }
      if (curve && guide) {
        const DUR = 36;                                   // 整条路线约 36 秒走完
        const el = (performance.now() - guideStart) / 1000;
        const u = Math.min(1, el / DUR);
        const pos = curve.getPointAt(u);
        const ahead = curve.getPointAt(Math.min(1, u + 0.01));
        guide.position.set(pos.x, 0.15, pos.z);
        guide.lookAt(ahead.x, guide.position.y, ahead.z);
        const moving = u < 1;
        const parts = guide.userData.parts;
        const swing = moving ? Math.sin(t * 9) * 0.5 : 0;
        parts.legL.rotation.x = swing;
        parts.legR.rotation.x = -swing;
        parts.armL.rotation.x = -swing;
        parts.armR.rotation.x = swing;
        guide.position.y = 0.15 + (moving ? Math.abs(Math.sin(t * 9)) * 0.07 : 0);
      }
    }
    animate();
  }

  /* 从 URL 读取路线：?route=钟楼,大雁塔,大唐不夜城 */
  try {
    const raw = new URLSearchParams(location.search).get('route');
    if (raw) {
      const names = raw.split(/[,，、;；>→\s]+/).map((s) => s.trim()).filter(Boolean);
      if (names.length) showRoute(names);
    }
  } catch (e) { /* 忽略 */ }

  /* 暴露给控制台 / 其他模块：window.__showRoute(['钟楼','大雁塔']) */
  window.__showRoute = showRoute;
  window.__clearRoute = clearRoute;
}
