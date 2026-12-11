/**
 * weather-scene.js — 给「长安夜 3D 导览」接上实时天气与光线
 * ---------------------------------------------------------------------------
 * 只做四件事，不碰你们的建模、交互和 DOM 结构：
 *   1. 天穹：按真实太阳位置调色（晨/昼/暮/夜），并画出雾里的地平线辉光
 *   2. 光：环境光/平行光/曝光/楼体自发光随天气与昼夜变化
 *   3. 雾与地面：颜色、浓度、地面反照率（雨天湿、雪天白）
 *   4. 降水：雨丝、雪片、雷电闪光
 *
 * 用法（index.html 里三行）：
 *   import { createWeather } from './weather-scene.js';
 *   const weather = createWeather({ scene, camera, renderer, mode: 'night' });
 *   // 在 tick() 里：weather.update(now)
 *
 * 依赖 ./weather.js（数据），three 走 index.html 里已有的 importmap。
 */

import * as THREE from 'three';
import { watchWeather, PRESETS, solarPosition, phaseOf, XIAN } from './weather.js';

const DEG = Math.PI / 180;
const clamp01 = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);
const smoothstep = (a, b, x) => { const t = clamp01((x - a) / (b - a)); return t * t * (3 - 2 * t); };

/* ==========================================================================
   调色板：三个基准时刻，其余时刻在它们之间插值
   ========================================================================== */

const NIGHT = {
  top: 0x070d20, horizon: 0x1d2b4d, ground: 0x080e1e,
  glow: 0xffa860, amb: 0x8fa3d9, dir: 0xdfe8ff,
  ambI: 0.86, dirI: 1.28, exp: 1.02, star: 1.00, emissive: 1.00
};

const DUSK = {
  top: 0x24214a, horizon: 0x9a5a44, ground: 0x1a1424,
  glow: 0xff8b4a, amb: 0xa98fbe, dir: 0xffb27a,
  ambI: 1.02, dirI: 1.70, exp: 1.05, star: 0.30, emissive: 1.15
};

const DAY = {
  top: 0x3f6fa6, horizon: 0xc3d7e8, ground: 0x2a3345,
  glow: 0xffe6c0, amb: 0xa9c1dc, dir: 0xfff4de,
  ambI: 2.30, dirI: 2.40, exp: 0.94, star: 0.00, emissive: 0.28
};

/* ==========================================================================
   云 / 雾纹理：等距柱状投影的柔和噪声，用来做"天色不匀"和地平线雾带
   ========================================================================== */

function makeNoiseTexture(W = 512, H = 256) {
  const cv = document.createElement('canvas');
  cv.width = W; cv.height = H;
  const ctx = cv.getContext('2d');
  const img = ctx.createImageData(W, H);

  // 多层值噪声（横向可无缝平铺）
  const octaves = [[8, 4, 0.50], [16, 8, 0.26], [32, 16, 0.14], [64, 32, 0.07], [128, 64, 0.03]];
  const grids = octaves.map(([gx, gy, amp]) => {
    const arr = new Float32Array(gx * gy);
    let s = 0x9e3779b9 ^ (gx * 7919) ^ (gy * 104729);
    for (let i = 0; i < arr.length; i++) {
      s = (s * 1664525 + 1013904223) >>> 0;
      arr[i] = (s >>> 8) / 16777216;
    }
    return { gx, gy, amp, arr };
  });

  const sm = (t) => t * t * (3 - 2 * t);

  for (let y = 0; y < H; y++) {
    const v = y / (H - 1);
    for (let x = 0; x < W; x++) {
      const u = x / W;
      let sum = 0, total = 0;
      for (const g of grids) {
        const fx = u * g.gx, fy = v * g.gy;
        const x0 = Math.floor(fx), y0 = Math.floor(fy);
        const tx = sm(fx - x0), ty = sm(fy - y0);
        const xa = ((x0 % g.gx) + g.gx) % g.gx;
        const xb = ((x0 + 1) % g.gx + g.gx) % g.gx;
        const ya = Math.min(g.gy - 1, Math.max(0, y0));
        const yb = Math.min(g.gy - 1, Math.max(0, y0 + 1));
        const v00 = g.arr[ya * g.gx + xa], v10 = g.arr[ya * g.gx + xb];
        const v01 = g.arr[yb * g.gx + xa], v11 = g.arr[yb * g.gx + xb];
        const a = v00 + (v10 - v00) * tx;
        const b = v01 + (v11 - v01) * tx;
        sum += (a + (b - a) * ty) * g.amp;
        total += g.amp;
      }
      const n = clamp01(sum / total);
      const g8 = Math.round(Math.pow(n, 1.1) * 255);
      const i = (y * W + x) * 4;
      img.data[i] = img.data[i + 1] = img.data[i + 2] = g8;
      img.data[i + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);

  const tex = new THREE.CanvasTexture(cv);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.ClampToEdgeWrapping;
  tex.anisotropy = 2;
  return tex;
}

/* ==========================================================================
   天穹着色器
   ========================================================================== */

const SKY_VERT = /* glsl */`
  varying vec3 vDir;
  void main() {
    vDir = position;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

const SKY_FRAG = /* glsl */`
  #include <common>

  varying vec3 vDir;

  uniform vec3  uTop, uHorizon, uGround, uGlow, uBody;
  uniform vec3  uBodyDir;
  uniform sampler2D uNoise;
  uniform float uTime, uHaze, uCloud, uBodySize, uBodyI, uFlash, uStar, uWind;

  // 便宜的点噪声，用来压暗部色带
  float dither(vec2 p) {
    return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453) - 0.5;
  }

  void main() {
    vec3 d = normalize(vDir);
    float h = d.y;

    // 竖直渐变：天顶 → 地平线
    float t = pow(clamp(h, 0.0, 1.0), 0.55);
    vec3 col = mix(uHorizon, uTop, t);

    // 地平线以下（镜头俯视时，这一圈就是远处的"背景"）
    col = mix(col, uGround, smoothstep(0.03, -0.14, h));

    // 雾里晕开的城市灯火：贴着地平线的一层暖光
    float band = exp(-pow((h - 0.012) / 0.085, 2.0));
    col += uGlow * band * uHaze;

    // 日出日落时，天空的冷暖不匀
    if (uCloud > 0.02 && h > -0.05) {
      float u = atan(d.z, d.x) / 6.2831853 + 0.5;
      float v = clamp(h * 2.2 + 0.45, 0.0, 1.0);
      float n = texture2D(uNoise, vec2(u * 2.0 + uTime * uWind * 0.0015, v * 0.5)).r;
      float n2 = texture2D(uNoise, vec2(u * 4.3 - uTime * uWind * 0.001, v * 0.5 + 0.31)).r;
      float c = n * 0.62 + n2 * 0.38;
      float cover = smoothstep(0.72 - uCloud * 0.55, 0.95 - uCloud * 0.45, c);
      cover *= smoothstep(-0.06, 0.12, h);
      col = mix(col, mix(uGround * 1.6, uHorizon * 0.75, t), cover * 0.55 * uCloud);
    }

    // 日/月本体
    float ca = max(dot(d, uBodyDir), 0.0);
    float disc = smoothstep(1.0 - uBodySize, 1.0 - uBodySize * 0.5, ca);
    float halo = pow(ca, 26.0) * 0.5 + pow(ca, 5.0) * 0.12;
    col += uBody * uBodyI * (disc * 1.8 + halo);

    // 闪电
    col += vec3(0.62, 0.72, 1.0) * uFlash;

    // 星星（云量越大越少）
    if (uStar > 0.01) {
      vec2 sp = vec2(atan(d.z, d.x) * 18.0, asin(clamp(h, -1.0, 1.0)) * 18.0);
      vec2 cell = floor(sp);
      float rnd = fract(sin(dot(cell, vec2(127.1, 311.7))) * 43758.5453);
      float rnd2 = fract(sin(dot(cell, vec2(269.5, 183.3))) * 43758.5453);
      float star = step(0.9955, rnd) * smoothstep(0.0, 0.25, h);
      float twinkle = 0.55 + 0.45 * sin(uTime * 1.7 + rnd2 * 40.0);
      col += vec3(0.82, 0.88, 1.0) * star * twinkle * uStar * 1.4;
    }

    col += dither(gl_FragCoord.xy) / 180.0;

    gl_FragColor = vec4(col, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }
`;

/* ==========================================================================
   降水
   ========================================================================== */

const RAIN_MAX = 1300;
const SNOW_MAX = 900;

function makeRain() {
  const geo = new THREE.BufferGeometry();
  const pos = new Float32Array(RAIN_MAX * 6);
  const drops = new Float32Array(RAIN_MAX * 4); // x, y, z, speed
  for (let i = 0; i < RAIN_MAX; i++) {
    drops[i * 4] = (Math.random() - 0.5) * 320;
    drops[i * 4 + 1] = Math.random() * 150;
    drops[i * 4 + 2] = (Math.random() - 0.5) * 320 + 26;
    drops[i * 4 + 3] = 42 + Math.random() * 34;
  }
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setDrawRange(0, 0);

  const mat = new THREE.LineBasicMaterial({
    color: 0xbcd4f0, transparent: true, opacity: 0,
    blending: THREE.AdditiveBlending, depthWrite: false, fog: false
  });
  const mesh = new THREE.LineSegments(geo, mat);
  mesh.frustumCulled = false;
  return { mesh, mat, geo, drops, pos };
}

function makeSnow() {
  const geo = new THREE.BufferGeometry();
  const pos = new Float32Array(SNOW_MAX * 3);
  const flake = new Float32Array(SNOW_MAX * 4);
  for (let i = 0; i < SNOW_MAX; i++) {
    flake[i * 4] = (Math.random() - 0.5) * 300;
    flake[i * 4 + 1] = Math.random() * 140;
    flake[i * 4 + 2] = (Math.random() - 0.5) * 300 + 26;
    flake[i * 4 + 3] = 3 + Math.random() * 4;
  }
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setDrawRange(0, 0);

  // 圆形柔边贴图
  const cv = document.createElement('canvas');
  cv.width = cv.height = 64;
  const g = cv.getContext('2d');
  const grd = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  grd.addColorStop(0, 'rgba(255,255,255,1)');
  grd.addColorStop(0.45, 'rgba(255,255,255,.85)');
  grd.addColorStop(1, 'rgba(255,255,255,0)');
  g.fillStyle = grd; g.fillRect(0, 0, 64, 64);
  const tex = new THREE.CanvasTexture(cv);

  const mat = new THREE.PointsMaterial({
    color: 0xeaf2ff, size: 1.15, map: tex, transparent: true, opacity: 0,
    depthWrite: false, blending: THREE.AdditiveBlending, sizeAttenuation: true, fog: false
  });
  const mesh = new THREE.Points(geo, mat);
  mesh.frustumCulled = false;
  return { mesh, mat, geo, flake, pos };
}

/* ==========================================================================
   主入口
   ========================================================================== */

export function createWeather(opts = {}) {
  const {
    scene, camera, renderer,
    mode = 'night',          // 'night' 保持长安夜；'auto' 跟随真实昼夜
    hud = true,
    autoStart = true,
    ambient: ambientRef,
    sun: sunRef,
    stars: starsRef,
    ground: groundRef,
    backdrop = 'sky',        // 'sky' 自绘天穹 ｜ 'image' 用 spot-bg 的图片当背景
    reduced = matchMedia('(prefers-reduced-motion: reduce)').matches
  } = opts;

  if (!scene || !camera || !renderer) throw new Error('createWeather: 需要 scene / camera / renderer');

  const state = {
    weather: null,
    condition: 'clear',
    preset: PRESETS.clear,
    mode,
    override: null,             // 预览用：强制某档天气
    time: new Date(),
    ready: false
  };

  /* ---------------- 场景引用（可显式传入，也可自动找） ---------------- */

  let ambient = ambientRef, sunLight = sunRef, stars = starsRef, ground = groundRef;
  if (!ambient || !sunLight || !stars || !ground) {
    scene.traverse((o) => {
      if (!ambient && o.isAmbientLight) ambient = o;
      if (!sunLight && o.isDirectionalLight) sunLight = o;
      if (!stars && o.isPoints) stars = o;
      if (!ground && o.isMesh && o.geometry?.type === 'CircleGeometry') ground = o;
    });
  }

  /* ------------------- 图片背景模式（spot-bg 接管背景） ------------------- */

  const useImageBg = backdrop === 'image';

  if (useImageBg) {
    if (ground) ground.visible = false;      // 地面圆盘会挡住底图
    // 远景剪影（0x0d1630 那 28 个盒子）在底图模式下会露成灰色剪影，直接收掉
    scene.traverse((o) => {
      if (o.isMesh && o.material && o.material.color && o.material.color.getHex() === 0x0d1630) {
        o.visible = false;
      }
    });
    scene.background = null;                 // 让画布透明，露出底图
    if (renderer) renderer.setClearAlpha?.(0);
    addContactShadows();
  }

  /** 给每个地标脚下加一块柔和投影，避免"凭空浮在底图上" */
  function addContactShadows() {
    const cv = document.createElement('canvas');
    cv.width = cv.height = 128;
    const g = cv.getContext('2d');
    const grd = g.createRadialGradient(64, 64, 6, 64, 64, 64);
    grd.addColorStop(0.00, 'rgba(0,0,0,.55)');
    grd.addColorStop(0.45, 'rgba(0,0,0,.30)');
    grd.addColorStop(1.00, 'rgba(0,0,0,0)');
    g.fillStyle = grd;
    g.fillRect(0, 0, 128, 128);

    const tex = new THREE.CanvasTexture(cv);
    const geo = new THREE.PlaneGeometry(1, 1);
    const mat = new THREE.MeshBasicMaterial({
      map: tex, transparent: true, depthWrite: false, fog: false
    });
    const targets = [];
    scene.traverse((o) => { if (o.userData && o.userData.id) targets.push(o); });
    targets.forEach((o) => {
      const m = new THREE.Mesh(geo, mat);
      m.rotation.x = -Math.PI / 2;
      m.scale.set(46, 46, 1);
      m.position.y = 0.05;
      m.renderOrder = 1;
      o.add(m);
    });
  }
  const starBase = stars ? { opacity: stars.material.opacity, color: stars.material.color.clone() } : null;
  if (stars) {
    // 原场景的星星被雾吃掉了，这里把它从雾里摘出来，才看得见"晴夜 vs 阴夜"
    stars.material.fog = false;
    stars.material.size = Math.max(stars.material.size, 2.2);
    stars.material.needsUpdate = true;
    stars.material.transparent = true;
  }
  const groundBase = ground ? { color: ground.material.color.clone(), rough: ground.material.roughness ?? 1 } : null;

  const emissiveMats = [];
  let scanned = false;
  function scanEmissive() {
    if (scanned) return;
    scanned = true;
    const seen = new Set();
    scene.traverse((o) => {
      const m = o.material;
      if (!m || !m.emissive || seen.has(m.uuid)) return;
      if ((m.emissiveIntensity ?? 1) <= 0 && m.emissive.getHex() === 0) return;
      seen.add(m.uuid);
      emissiveMats.push({ mat: m, base: m.emissive.clone() });
    });
  }

  /* ---------------------------- 天穹 ---------------------------- */

  const noiseTex = makeNoiseTexture(512, 256);
  const skyUniforms = {
    uTop: { value: new THREE.Color(NIGHT.top) },
    uHorizon: { value: new THREE.Color(NIGHT.horizon) },
    uGround: { value: new THREE.Color(NIGHT.ground) },
    uGlow: { value: new THREE.Color(NIGHT.glow) },
    uBody: { value: new THREE.Color(NIGHT.dir) },
    uBodyDir: { value: new THREE.Vector3(0, 1, 0) },
    uNoise: { value: noiseTex },
    uTime: { value: 0 },
    uHaze: { value: 0 },
    uCloud: { value: 0 },
    uBodySize: { value: 0.0006 },
    uBodyI: { value: 1 },
    uFlash: { value: 0 },
    uStar: { value: 0 },
    uWind: { value: 0.3 }
  };

  const skyGeo = new THREE.SphereGeometry(470, 40, 24);
  const skyMat = new THREE.ShaderMaterial({
    uniforms: skyUniforms,
    vertexShader: SKY_VERT,
    fragmentShader: SKY_FRAG,
    side: THREE.BackSide,
    depthWrite: false,
    depthTest: false,
    fog: false,
    toneMapped: true
  });
  const sky = new THREE.Mesh(skyGeo, skyMat);
  sky.renderOrder = -1000;
  sky.frustumCulled = false;
  if (backdrop === 'sky') scene.add(sky);

  /* ------------------------------------------------ 远景地面
     原场景地面只有 r=240 的圆盘，圆盘边缘会露出来。这里垫一张更大的地面，
     让"远处"完全交给雾来定义——不同天气的"背景"就是这层雾。
     ---------------------------------------------------------------- */

  const farGround = new THREE.Mesh(
    new THREE.CircleGeometry(3000, 48),
    new THREE.MeshBasicMaterial({ color: 0x0b1437, fog: true })
  );
  farGround.rotation.x = -Math.PI / 2;
  farGround.position.y = -0.4;
  farGround.renderOrder = -1;
  if (backdrop === 'sky') scene.add(farGround);

  /* ---------------------------- 降水 ---------------------------- */

  const rain = makeRain();
  const snow = makeSnow();
  scene.add(rain.mesh, snow.mesh);

  /* ---------------------------- 状态动画 ---------------------------- */

  const cur = {
    top: new THREE.Color(NIGHT.top),
    horizon: new THREE.Color(NIGHT.horizon),
    ground: new THREE.Color(NIGHT.ground),
    glow: new THREE.Color(NIGHT.glow),
    amb: new THREE.Color(NIGHT.amb),
    dir: new THREE.Color(NIGHT.dir),
    ambI: NIGHT.ambI, dirI: NIGHT.dirI, exp: NIGHT.exp, star: NIGHT.star,
    emissive: NIGHT.emissive, fogNear: 110, fogFar: 440,
    rain: 0, snow: 0, cloud: 0, haze: 0, wind: 0.3
  };
  const tgt = { ...cur, top: cur.top.clone(), horizon: cur.horizon.clone(), ground: cur.ground.clone(), glow: cur.glow.clone(), amb: cur.amb.clone(), dir: cur.dir.clone() };

  const _tmp = new THREE.Color();
  const _dir = new THREE.Vector3();
  const _dir2 = new THREE.Vector3();

  let flash = 0, nextFlash = Infinity, lastBright = false;

  /* ---------------------------- 目标计算 ---------------------------- */

  function computeTargets() {
    const w = state.weather;
    if (!w) return;
    const p = state.preset;
    const altDeg = (w.sun?.alt ?? -30) / DEG;

    // 三个时刻的权重
    const dusk = Math.exp(-Math.pow((altDeg - 2) / 8.5, 2));
    let day = clamp01((altDeg + 3) / 13);
    if (state.mode === 'night') day = 0;   // 常夜模式：不论几点都按夜色调色

    const mixCol = (a, b, c, out) => {
      out.setHex(a).lerp(_tmp.setHex(b), day);
      out.lerp(_tmp.setHex(c), dusk * (1 - day * 0.55));
      return out;
    };

    mixCol(NIGHT.top, DAY.top, DUSK.top, tgt.top);
    mixCol(NIGHT.horizon, DAY.horizon, DUSK.horizon, tgt.horizon);
    mixCol(NIGHT.ground, DAY.ground, DUSK.ground, tgt.ground);
    mixCol(NIGHT.glow, DAY.glow, DUSK.glow, tgt.glow);
    mixCol(NIGHT.amb, DAY.amb, DUSK.amb, tgt.amb);
    mixCol(NIGHT.dir, DAY.dir, DUSK.dir, tgt.dir);

    // 天气：降饱和 + 压暗
    const sat = p.sat;
    for (const key of ['top', 'horizon', 'ground', 'glow', 'amb', 'dir']) {
      const c = tgt[key];
      const l = c.r * 0.30 + c.g * 0.59 + c.b * 0.11;
      c.lerp(_tmp.setRGB(l, l, l), 1 - sat);
    }

    tgt.ambI = (NIGHT.ambI + (DAY.ambI - NIGHT.ambI) * day) * (1 + 0.22 * dusk) * p.dim;
    tgt.dirI = (NIGHT.dirI + (DAY.dirI - NIGHT.dirI) * day) * (1 + 0.42 * dusk) * p.dim;
    tgt.exp = p.exp * (NIGHT.exp + (DAY.exp - NIGHT.exp) * day);
    tgt.emissive = (NIGHT.emissive + (DAY.emissive - NIGHT.emissive) * day) * (1 - (1 - p.dim) * 0.35);
    tgt.star = NIGHT.star * (1 - day) * (1 - p.cloud * 0.92) * (1 - p.fogAmt * 0.85);

    tgt.fogNear = p.fogNear * (0.85 + 0.15 * (1 - day));
    tgt.fogFar = p.fogFar * (0.85 + 0.15 * (1 - day));
    if (useImageBg) { tgt.fogNear = 90; tgt.fogFar = 235; }
    tgt.rain = p.rain;
    tgt.snow = p.snow;
    tgt.cloud = p.cloud;
    tgt.haze = p.fogAmt + p.rain * 0.35 + p.snow * 0.30 + (p.cloud - 0.5) * 0.2;
    tgt.wind = 0.2 + p.wind * 1.4;
  }

  /* ---------------------------- 每帧应用 ---------------------------- */

  const fogColor = new THREE.Color(NIGHT.horizon);
  let lastT = performance.now() / 1000;

  let firstApply = true;

  function apply(dt, tSec) {
    // 首帧直接对齐目标（避免一进页面就从错误的天色淡入），之后才做缓动
    const k = firstApply ? 1 : 1 - Math.exp(-dt * 1.6);
    firstApply = false;
    for (const key of ['ambI', 'dirI', 'exp', 'star', 'emissive', 'fogNear', 'fogFar', 'rain', 'snow', 'cloud', 'haze', 'wind']) {
      cur[key] += (tgt[key] - cur[key]) * k;
    }
    for (const key of ['top', 'horizon', 'ground', 'glow', 'amb', 'dir']) {
      cur[key].lerp(tgt[key], k);
    }

    // 天穹
    sky.position.copy(camera.position);
    skyUniforms.uTop.value.copy(cur.top);
    skyUniforms.uHorizon.value.copy(cur.horizon);
    skyUniforms.uGround.value.copy(cur.ground);
    skyUniforms.uGlow.value.copy(cur.glow);
    skyUniforms.uHaze.value = cur.haze;
    skyUniforms.uCloud.value = cur.cloud;
    skyUniforms.uStar.value = cur.star;
    skyUniforms.uWind.value = cur.wind;
    skyUniforms.uTime.value = tSec;

    // 日/月
    const w = state.weather;
    if (w?.sun) {
      const alt = w.sun.alt, az = w.sun.az;
      const dir = _dir.set(Math.cos(alt) * Math.sin(az), Math.sin(alt), -Math.cos(alt) * Math.cos(az));
      const isDay = alt > -2 * DEG;
      const bodyDir = isDay ? dir : _dir2.copy(dir).multiplyScalar(-1).setY(Math.max(0.18, -dir.y));
      skyUniforms.uBodyDir.value.copy(bodyDir).normalize();
      skyUniforms.uBody.value.copy(cur.dir);
      skyUniforms.uBodySize.value = isDay ? 0.00055 : 0.00040;
      skyUniforms.uBodyI.value = (isDay ? 1.15 : 0.85) * (1 - cur.cloud * 0.88) * (1 - cur.haze * 0.35);

      if (sunLight) {
        sunLight.position.copy(bodyDir).normalize().multiplyScalar(160);
        sunLight.color.copy(cur.dir);
        sunLight.intensity = cur.dirI * (1 - cur.cloud * 0.55);
      }
    }

    // 闪电
    if (state.condition === 'thunder' && tSec > nextFlash) {
      flash = 0.9 + Math.random() * 0.5;
      nextFlash = tSec + 4 + Math.random() * 9;
    }
    flash *= Math.exp(-dt * 7);
    skyUniforms.uFlash.value = flash;

    // 雾 + 背景
    fogColor.copy(cur.ground).lerp(cur.horizon, 0.5 + 0.18 * clamp01(cur.haze));
    if (state.preset.fogTint) {
      fogColor.lerp(_tmp.setHex(state.preset.fogTint), state.preset.fogTintAmt ?? 0.4);
    }
    if (scene.fog) {
      scene.fog.color.copy(fogColor);
      if ('near' in scene.fog) scene.fog.near = cur.fogNear;
      if ('far' in scene.fog) scene.fog.far = cur.fogFar;
    }
    if (scene.background && scene.background.isColor) scene.background.copy(fogColor);
    // 远景统一落到雾色，地面圆盘边缘才不会露出接缝
    skyUniforms.uGround.value.copy(fogColor);

    // 光
    if (ambient) {
      ambient.color.copy(cur.amb);
      ambient.intensity = cur.ambI + flash * 1.6;
    }
    renderer.toneMappingExposure = cur.exp + flash * 0.12;

    // 楼体自发光：白天收、夜里亮
    for (const e of emissiveMats) e.mat.emissive.copy(e.base).multiplyScalar(cur.emissive);

    // 地面：雨湿、雪白
    if (ground && groundBase) {
      ground.material.color.copy(groundBase.color).lerp(cur.ground, 0.55);
      ground.material.roughness = groundBase.rough * (1 - cur.rain * 0.55) + cur.snow * 0.12;
    }


    // 白天（仅 mode:'auto'）给页面加浅色标记，让界面文字跟着变深
    const bright = state.mode === 'auto' && ((state.weather?.sun?.alt ?? 0) / DEG) > 15;
    if (bright !== lastBright) {
      lastBright = bright;
      document.documentElement.classList.toggle('wx-daybright', bright);
    }

    // 星星
    if (stars && starBase) {
      stars.material.opacity = starBase.opacity * clamp01(cur.star + flash * 0.3);
    }

    // 降水
    rain.mat.opacity = clamp01(cur.rain) * 0.45;
    rain.geo.setDrawRange(0, Math.floor(RAIN_MAX * clamp01(cur.rain)));
    snow.mat.opacity = clamp01(cur.snow) * 0.7;
    snow.geo.setDrawRange(0, Math.floor(SNOW_MAX * clamp01(cur.snow)));
  }

  /* ---------------------------- 降水更新 ---------------------------- */

  function stepRain(dt, tSec) {
    if (cur.rain < 0.01) return;
    const n = Math.floor(RAIN_MAX * clamp01(cur.rain));
    const p = rain.pos, d = rain.drops;
    const wx = Math.cos(tSec * 0.1) * cur.wind * 6;
    const wz = Math.sin(tSec * 0.08) * cur.wind * 4;
    const len = 1.8 + cur.rain * 1.6;
    for (let i = 0; i < n; i++) {
      const o = i * 4, q = i * 6;
      d[o + 1] -= d[o + 3] * dt * (0.9 + cur.rain * 0.5);
      d[o] += wx * dt;
      d[o + 2] += wz * dt;
      if (d[o + 1] < -2) {
        d[o + 1] = 130 + Math.random() * 40;
        d[o] = (Math.random() - 0.5) * 320;
        d[o + 2] = (Math.random() - 0.5) * 320 + 26;
      }
      p[q] = d[o]; p[q + 1] = d[o + 1]; p[q + 2] = d[o + 2];
      p[q + 3] = d[o] + wx * 0.06;
      p[q + 4] = d[o + 1] - len;
      p[q + 5] = d[o + 2] + wz * 0.06;
    }
    rain.geo.attributes.position.needsUpdate = true;
  }

  function stepSnow(dt, tSec) {
    if (cur.snow < 0.01) return;
    const n = Math.floor(SNOW_MAX * clamp01(cur.snow));
    const p = snow.pos, f = snow.flake;
    for (let i = 0; i < n; i++) {
      const o = i * 4, q = i * 3;
      f[o + 1] -= f[o + 3] * dt * 1.6;
      f[o] += Math.sin(tSec * 0.6 + i) * 0.9 * dt + cur.wind * dt * 2.2;
      f[o + 2] += Math.cos(tSec * 0.45 + i * 0.7) * 0.7 * dt;
      if (f[o + 1] < -2) {
        f[o + 1] = 120 + Math.random() * 40;
        f[o] = (Math.random() - 0.5) * 300;
        f[o + 2] = (Math.random() - 0.5) * 300 + 26;
      }
      p[q] = f[o]; p[q + 1] = f[o + 1]; p[q + 2] = f[o + 2];
    }
    snow.geo.attributes.position.needsUpdate = true;
  }

  /* ---------------------------- 数据订阅 ---------------------------- */

  function onWeather(w) {
    state.weather = w;
    const key = state.override || w.condition;
    state.condition = key;
    state.preset = PRESETS[key] || PRESETS.clear;
    state.ready = true;
    computeTargets();
    hudUpdate();
  }

  /* ---------------------------- HUD ---------------------------- */

  let hudEl = null;
  const fmtTime = (d) => new Intl.DateTimeFormat('zh-CN', {
    timeZone: XIAN.tz, hour: '2-digit', minute: '2-digit', hour12: false
  }).format(d);
  // "2026-12-10T07:38" / "07:38:00" → "07:38"
  const hhmm = (s) => {
    if (!s) return '--:--';
    const m = String(s).match(/(\d{2}):(\d{2})/);
    return m ? `${m[1]}:${m[2]}` : String(s);
  };

  function buildHud() {
    if (!hud) return null;
    hudEl = document.createElement('div');
    hudEl.className = 'wx-hud';
    hudEl.innerHTML = `
      <div class="wx-hud__top">
        <span class="wx-hud__city">${XIAN.name}</span>
        <span class="wx-hud__live"><i></i>实时天气</span>
      </div>
      <div class="wx-hud__main">
        <span class="wx-hud__temp">--</span><span class="wx-hud__unit">°C</span>
        <span class="wx-hud__type">--</span>
      </div>
      <div class="wx-hud__meta wx-hud__wind">--</div>
      <div class="wx-hud__meta wx-hud__sun">--</div>
      <div class="wx-hud__src">--</div>`;
    document.body.appendChild(hudEl);
    return hudEl;
  }

  function hudUpdate() {
    if (!hudEl || !state.weather) return;
    const w = state.weather;
    const p = state.preset;
    const temp = w.temp == null ? '--' : Math.round(w.temp);
    hudEl.querySelector('.wx-hud__temp').textContent = temp;
    hudEl.querySelector('.wx-hud__type').textContent = p.label;
    hudEl.querySelector('.wx-hud__wind').textContent = [
      w.windSpeed != null
        ? `风 ${Math.round(w.windSpeed)} km/h`
        : (w.windDir && w.windLevel != null ? `${w.windDir} ${w.windLevel}级` : null),
      w.humidity != null ? `湿度 ${w.humidity}%` : null,
      w.quality ? `空气 ${w.quality}` : null
    ].filter(Boolean).join(' · ') || '—';
    hudEl.querySelector('.wx-hud__sun').textContent =
      w.sunrise && w.sunset
        ? `日出 ${hhmm(w.sunrise)} · 日落 ${hhmm(w.sunset)}`
        : `此刻 ${fmtTime(new Date())}`;
    hudEl.querySelector('.wx-hud__src').textContent = ({ 'local-api': '后端实况', 'open-meteo': 'Open-Meteo', offline: '离线兜底', boot: '初始化' }[w.source] || w.source) +
      ' · ' + fmtTime(new Date(w.fetchedAt || Date.now())) + ' 更新';
    hudEl.dataset.condition = state.condition;
    hudEl.dataset.phase = phaseOf(w.sun?.alt ?? 0, new Date());
    hudEl.classList.toggle('is-stale', !!w.stale);
  }

  buildHud();

  /* ---------------------------- 对外接口 ---------------------------- */

  const api = {
    /** 每帧调用；now 用 requestAnimationFrame 的时间戳 */
    update(now) {
      const tSec = (now || performance.now()) / 1000;
      const dt = Math.min(0.05, Math.max(0.001, tSec - lastT));
      lastT = tSec;

      if (!scanned) scanEmissive();

      // 太阳位置每秒重算一次（便宜），保证跨过日落时天色自然过渡
      if (state.weather && (!api._lastSolar || tSec - api._lastSolar > 1)) {
        api._lastSolar = tSec;
        const d = state.timeOverride || new Date();
        state.weather.sun = solarPosition(d);
        state.weather.phase = phaseOf(state.weather.sun.alt, d);
        computeTargets();
      }

      apply(dt, tSec);
      stepRain(dt, tSec);
      stepSnow(dt, tSec);
    },

    /** 手动切换天气（预览 / 演示用），传 null 恢复实时 */
    setOverride(cond) {
      state.override = cond || null;
      onWeather(state.weather || { condition: 'clear', preset: PRESETS.clear });
    },

    /** 固定时间，用来预览某个时刻的光线；传 null 恢复真实时间 */
    setTime(d) { state.timeOverride = d || null; },

    setMode(m) { state.mode = m === 'auto' ? 'auto' : 'night'; computeTargets(); },

    get state() { return { ...state, cur }; },

    // 调试：控制台里可直接拿到这些对象
    _debug: { sky, farGround, ground, stars, rain: rain.mesh, snow: snow.mesh },

    dispose() {
      stopWatch?.();
      scene.remove(sky, farGround, rain.mesh, snow.mesh);
      farGround.geometry.dispose(); farGround.material.dispose();
      skyGeo.dispose(); skyMat.dispose();
      rain.geo.dispose(); rain.mat.dispose();
      snow.geo.dispose(); snow.mat.dispose();
      noiseTex.dispose();
      hudEl?.remove();
      hudEl = null;
    }
  };

  /* ---------------------------- 启动数据 ---------------------------- */

  // 预览参数：?wx=rain 强制天气，?t=2026-12-10T17:40:00+08:00 固定时刻
  const qs = new URLSearchParams(location.search);
  if (qs.get('wx') && PRESETS[qs.get('wx')]) api.setOverride(qs.get('wx'));
  if (qs.get('t')) {
    const d = new Date(qs.get('t'));
    if (!Number.isNaN(d.getTime())) api.setTime(d);
  }

  let stopWatch = null;
  if (autoStart) {
    stopWatch = watchWeather(onWeather, {
      onError: () => { /* 静默：页面已有兜底天气 */ }
    });
  }

  // 首帧先给一个可用状态，避免网络慢时画面突变
  if (!state.weather) onWeather({
    condition: 'clear', preset: PRESETS.clear, sun: solarPosition(state.timeOverride || new Date()),
    temp: null, fetchedAt: Date.now(), source: 'boot', stale: true
  });

  // 调试用：控制台里 __xianWeather.setOverride('snow') 可即时预览
  if (typeof window !== 'undefined') window.__xianWeather = api;

  return api;
}
