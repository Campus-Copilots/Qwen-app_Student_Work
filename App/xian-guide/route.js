// ===================== 规划路线 · 金线动态导览 =====================
// 用法：在 3D 沙盘地址后加 route 参数，例如
//   http://127.0.0.1:8999/?route=钟楼,陕西历史博物馆,大雁塔,大唐不夜城
// 智能行程规划（planner_ui.py）生成行程后会自动给出带路线参数的链接。
import * as THREE from 'three';
import { LANDMARKS } from './data.js?v=8';
import { EXTRA_SPOTS } from './city.js?v=42';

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
  ['yongningmen', ['永宁门', '南门', '南门城墙']],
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
  let group = null;      // 路线整体（金线 + 光点 + 标签）
  let curve = null;
  let pulses = [];
  let guide = null;      // 沿路线行走的导览小人
  let guideStart = 0;
  let rafId = 0;
  let card = null;

  function clearRoute(keepUrl = false) {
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
    const spots = [];
    const skipped = [];
    const seen = new Set();
    names.forEach((raw) => {
      const s = resolveSpot(raw);
      if (s && sb.getSpotPos(s.id)) {
        // 同一景点只保留一次（如“大雁塔”和“大雁塔北广场”都指向大雁塔）
        if (!seen.has(s.id)) { seen.add(s.id); spots.push(s); }
      } else if ((raw || '').trim()) skipped.push(raw.trim());
    });
    if (!spots.length) return;

    group = new THREE.Group();
    group.name = 'plan-route';
    const pts = spots.map((s) => {
      const p = sb.getSpotPos(s.id);
      return new THREE.Vector3(p.x, 2.4, p.z);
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

    /* 金线：外发光管 + 亮金内核 */
    if (pts.length >= 2) {
      curve = new THREE.CatmullRomCurve3(pts, false, 'centripetal', 0.6);
      const segs = Math.max(120, pts.length * 60);
      const glow = new THREE.Mesh(
        new THREE.TubeGeometry(curve, segs, 1.25, 8, false),
        new THREE.MeshBasicMaterial({ color: 0xffc23e, transparent: true, opacity: 0.28, depthWrite: false })
      );
      group.add(glow);
      const core = new THREE.Mesh(
        new THREE.TubeGeometry(curve, segs, 0.55, 8, false),
        new THREE.MeshBasicMaterial({ color: 0xffb52e })
      );
      group.add(core);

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

      /* 导览小人：沿金线从起点走到终点 */
      guide = buildGuide();
      guideStart = performance.now();
      group.add(guide);
    }

    sb.scene.add(group);

    /* 路线说明卡片（动态创建，不改动现有 CSS） */
    card = document.createElement('div');
    card.style.cssText =
      'position:fixed;left:50%;bottom:56px;transform:translateX(-50%);z-index:60;' +
      'max-width:86vw;padding:12px 18px;border-radius:14px;' +
      'background:rgba(40,28,8,0.86);border:1px solid #ffd76a;color:#ffe6a8;' +
      'font:14px/1.8 "Microsoft YaHei",sans-serif;box-shadow:0 6px 30px rgba(255,195,62,0.25);' +
      'backdrop-filter:blur(6px);';
    const title = document.createElement('div');
    title.style.cssText = 'font-weight:700;color:#ffd76a;margin-bottom:2px;';
    title.textContent = '🧭 规划路线 · 金线动态导览';
    const body = document.createElement('div');
    body.textContent = spots.map((s, i) => (i + 1) + ' ' + s.name).join(' → ');
    card.appendChild(title); card.appendChild(body);
    if (skipped.length) {
      const tip = document.createElement('div');
      tip.style.cssText = 'font-size:12px;opacity:0.75;';
      tip.textContent = '（沙盘暂无点位，已跳过：' + skipped.join('、') + '）';
      card.appendChild(tip);
    }
    const close = document.createElement('button');
    close.textContent = '✕ 清除路线';
    close.style.cssText =
      'margin-top:6px;background:none;border:1px solid #ffd76a;color:#ffd76a;' +
      'border-radius:8px;padding:2px 12px;cursor:pointer;font-size:12px;';
    close.onclick = clearRoute;
    card.appendChild(close);
    document.body.appendChild(card);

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
