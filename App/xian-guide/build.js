/**
 * build.js — 长安沙盘的全部建筑模型（唯一存放处）
 * =============================================================================
 * 两类 builder，区别只在「材质从哪来」：
 *   A. 五个主地标：buildZhonglou / buildShaanxiMuseum / buildDayanta /
 *      buildTangMall / buildMixc —— 内部自造材质（本地 mat 辅助），
 *      摆进场景后由 city.js 的 adoptModel + repaintLegacy 接管昼夜换色。
 *   B. 简模与专用模型：buildGulou / buildShuyuanmen / buildGuangrensi /
 *      buildXiaoyanta / buildChenghuang / buildQingzhensi / buildTvTower /
 *      buildCampus —— 签名 buildXxx(mt, C)，mt 是 city.js 注入的 makeMat，
 *      材质会登记进 registry，昼夜自动换色；C 是 city.js 的调色板。
 * 几何辅助：box/hipRoof（A 类用）、bx/roofPyramid（B 类用，带阴影）。
 * 单位：场景单位（水平 1 单位 ≈ 50 m），每个 builder 原点在建筑底面中心。
 * =============================================================================
 */

import * as THREE from 'three';

// 通用材质（A 类地标内部使用）
const mat = (c, e = 0x000000, ei = 0) =>
  new THREE.MeshStandardMaterial({ color: c, emissive: e, emissiveIntensity: ei, roughness: .8 });
const box = (w, h, d, m, x, y, z, g = new THREE.Group()) => {
  const b = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), m);
  b.position.set(x, y, z); g.add(b); return b;
};
// 攒尖/庑殿顶：四棱锥压扁
const hipRoof = (w, h, d, m, x, y, z, g) => {
  const r = new THREE.Mesh(new THREE.ConeGeometry(Math.max(w, d) * .78, h, 4), m);
  r.rotation.y = Math.PI / 4; r.scale.set(w / Math.max(w, d), 1, d / Math.max(w, d));
  r.position.set(x, y, z); g.add(r); return r;
};

// 五个主地标（程序化建模）
export function buildZhonglou(){            // 钟楼：石基座 + 朱红木身 + 双重绿檐 + 金顶 
  const g = new THREE.Group();
  const wood = mat(0x8e2f22, 0x300b06, .4);
  const beam = mat(0x3f4452);                                 // 额枋 / 栏杆深棕灰
  const tile = mat(0x1f7a4d, 0x062410, .5);                      // 绿琉璃瓦
  const win = mat(0xffd88a, 0xffb45e, 1.2);                      // 暖窗

  box(14,2.5,14, mat(0x5a5f6e), 0,1.25,0, g);                    // 石台基
  box(11,.7,11, mat(0x3f4452), 0,2.85,0, g);                     // 台阶檐
  // 台基四面台阶（南、北、东、西各三级踏步）
  [-1, 1].forEach((s) => {
    box(6.4,.42,.9, beam, 0,.21, s*7.35, g);
    box(5.4,.42,.9, beam, 0,.63, s*6.95, g);
    box(4.4,.42,.9, beam, 0,1.05, s*6.55, g);
    box(.9,.42,6.4, beam, s*7.35,.21, 0, g);
  });

  box(8.6,5,8.6, wood, 0,5.6,0, g);                              // 一层木身
  // 一层四角朱红立柱（立在台基檐上，支撑屋檐）
  const colGeo = new THREE.CylinderGeometry(.42,.5,5.2, 10);
  [[-3.7,-3.7],[3.7,-3.7],[3.7,3.7],[-3.7,3.7]].forEach(([x,z]) => {
    const c = new THREE.Mesh(colGeo, wood); c.position.set(x,5.6,z); g.add(c);
  });
  // 一层上下额枋压条
  box(9.2,.5,9.2, beam, 0,3.45,0, g);
  box(9.2,.5,9.2, beam, 0,7.75,0, g);
  hipRoof(12.4,2.6,12.4, tile, 0,9.4,0, g);                      // 一重檐
  // 一层四面暖窗（前后左右）
  box(4.6,2.2,.2, win, 0,5.6,4.32, g); box(4.6,2.2,.2, win, 0,5.6,-4.32, g);
  box(.2,2.2,4.6, win, 4.32,5.6,0, g); box(.2,2.2,4.6, win, -4.32,5.6,0, g);

  box(6.8,3.6,6.8, wood, 0,12.3,0, g);                           // 二层木身
  // 二层回廊栏杆（四周一圈矮栏板）
  box(7.4,.5,.28, beam, 0,10.6, 3.5, g); box(7.4,.5,.28, beam, 0,10.6,-3.5, g);
  box(.28,.5,7.4, beam, 3.5,10.6, 0, g); box(.28,.5,7.4, beam, -3.5,10.6,0, g);
  box(7.2,.4,7.2, beam, 0,14.15,0, g);                          // 二层檐下枋
  hipRoof(9.6,2.4,9.6, tile, 0,15.3,0, g);                       // 二重檐
  box(3.8,1.6,.2, win, 0,12.3,3.42, g); box(3.8,1.6,.2, win, 0,12.3,-3.42, g);
  const spire = new THREE.Mesh(new THREE.SphereGeometry(.9,12,10),
    mat(0xe8b458, 0x6b4c14, .9));                                 // 宝顶
  spire.position.y = 17.4; g.add(spire);
  return g;
}
export function buildShaanxiMuseum(){       // 陕历博：白墙灰瓦 唐风现代馆 
  const g = new THREE.Group();
  const wall = mat(0xe8e2d4), roof = mat(0x4a5060), stone = mat(0x8b8f9c);
  const warm = mat(0xffd88a,0xffb45e,1.1);
  box(16,5,10, wall, 0,2.5,0, g);                                // 中央大厅
  hipRoof(18,2.8,12, roof, 0,6.4,0, g);                          // 中央大屋顶
  box(7,3.4,8, wall, -11,1.7,0, g);  hipRoof(8.4,1.8,9, roof, -11,4,0, g);   // 左翼
  box(7,3.4,8, wall,  11,1.7,0, g);  hipRoof(8.4,1.8,9, roof,  11,4,0, g);  // 右翼
  box(17.5,.5,11.5, stone, 0,.25,0, g);                           // 基座
  // 正门三级台阶
  box(9,.35,1.1, stone, 0,.17,5.6, g);
  box(7.6,.35,1.1, stone, 0,.52,5.2, g);
  box(6.2,.35,1.1, stone, 0,.87,4.8, g);
  // 正面门廊：四根方柱 + 檐口横梁
  [-3.6,-1.2,1.2,3.6].forEach((x) => box(.7,4.4,.7, stone, x,2.5,4.9, g));
  box(15.4,.5,1.0, stone, 0,4.85,4.9, g);
  box(10,2.6,.2, warm, 0,2.6,5.01, g);                           // 正面暖窗带
  box(2.6,2.8,.25, warm, 0,1.9,5.06, g);                         // 入口暖门
  return g;
}
export function buildDayanta(){             // 大雁塔：七层楼阁式砖塔，逐层收分
  const g = new THREE.Group();
  const brick = mat(0xc7a16b, 0x241505, .25);
  const eave = mat(0x8a6a45);
  const win = mat(0xffd88a,0xffb45e,1.1);
  const stone = mat(0x5a5f6e);
  // 方形基座 + 台阶
  box(11.4,1.4,11.4, stone, 0,.7,0, g);
  box(8.4,.4,1.4, stone, 0,.2,6.4, g);
  box(6.8,.4,1.4, stone, 0,.6,6.0, g);
  let w = 10, h = 1.4;
  for (let i=0;i<7;i++){
    const lh = 3.4 - i*.12;
    box(w,lh,w, brick, 0,h+lh/2,0, g);
    box(w+1.1,.5,w+1.1, eave, 0,h+lh+.25,0, g);                  // 每层檐
    box(w+.4,.22,w+.4, stone, 0,h+.2,0, g);                      // 檐下腰线
    // 每层南北双面窗（东、西各开小龛）
    box(1.2,1.5,.2, win, 0,h+lh/2, w/2+.01, g);
    box(1.2,1.5,.2, win, 0,h+lh/2,-w/2-.01, g);
    box(.2,1.2,1.2, brick, w/2+.01,h+lh/2,0, g);
    box(.2,1.2,1.2, brick,-w/2-.01,h+lh/2,0, g);
    h += lh + .6; w *= .88;
  }
  hipRoof(w+2.2,2.2,w+2.2, mat(0x5c4630), 0,h+.8,0, g);          // 塔顶
  // 塔刹：相轮细柱 + 宝珠
  const pole = new THREE.Mesh(new THREE.CylinderGeometry(.16,.22,1.6,8), mat(0xe8b458,0x6b4c14,.6));
  pole.position.y = h+2.0; g.add(pole);
  const pearl = new THREE.Mesh(new THREE.SphereGeometry(.42,10,8), mat(0xe8b458,0x6b4c14,.9));
  pearl.position.y = h+2.95; g.add(pearl);
  return g;
}
export function buildTangMall(){            // 大唐不夜城：唐风建筑群 + 灯笼街
  const g = new THREE.Group();
  const wall = mat(0xd8cbb0), roof = mat(0x9e2f22, 0x2a0a06, .35);
  const beam = mat(0x6b7280), win = mat(0xffd88a,0xffb45e,1.15);
  [-14,0,14].forEach((x,i)=>{                                    // 三座唐风殿宇
    box(9,4.2,7, wall, x,2.1,0, g);
    // 檐下额枋 + 正面立柱
    box(9.6,.5,7.4, beam, x,4.15,0, g);
    [-3.4,3.4].forEach((dx) => box(.6,4,.6, beam, x+dx,2.0,3.2, g));
    hipRoof(11,2.2,8.6, roof, x,5.2,0, g);
    box(5,2,.2, win, x,2.4,3.51, g);
    if(i===1){ box(11,.6,8.4, beam, x,.3,0, g); }       // 中殿台基
  });
  const lanternMat = mat(0xff3b30, 0xff2a20, 1.4);
  g.userData.lanterns = [];
  for (let i=0;i<8;i++){                                         // 一排红灯笼
    const s = new THREE.Mesh(new THREE.SphereGeometry(.55,10,8), lanternMat.clone());
    s.position.set(-17.5 + i*5, 3.2, 6.5);
    g.add(s); g.userData.lanterns.push(s);
  }
  // 步道两侧灯柱
  const poleMat = mat(0x3f4452);
  [-18.5,-13,-7.5,-2,3.5,9,14.5,18.5].forEach((x,i)=>{
    const pz = i%2 ? 4.6 : 8.4;
    box(.18,2.4,.18, poleMat, x,1.2,pz, g);
    box(.5,.4,.5, win, x,2.5,pz, g);
  });
  box(42,.14,5, mat(0x2a1416,0x5a2018,.5), 0,.07,6.5, g);        // 暖光街面
  return g;
}
export function buildMixc(){                // 万象城：现代玻璃 mall + 发光招牌
  const g = new THREE.Group();
  const glass = mat(0x2b4a6b, 0x0a1a2e, .6);
  const slab = mat(0x9fb3c8);
  box(18,7,12, glass, 0,3.5,0, g);
  box(6,9.5,10, glass, 7,4.75,-1, g);                            // 高低错动体量
  // 裙房 + 入口雨棚
  box(20,2.2,13, glass, -1,1.1,0, g);
  box(6.5,.35,2.6, slab, 0,2.6,6.6, g);
  const strip = mat(0x4cc9f0, 0x4cc9f0, 1.2);
  for (let i=0;i<3;i++) box(18.2,.5,.2, strip, 0,1.6+i*2.1,6.01, g);   // 横向灯带
  // 幕墙竖向分格肋
  [-7,-3.5,0,3.5,7].forEach((x) => box(.18,6.6,.18, slab, x,3.5,6.02, g));
  const sign = new THREE.Mesh(new THREE.PlaneGeometry(8,2),
    mat(0x111827, 0xffffff, .9));
  sign.position.set(0,8.2,6.1); g.add(sign);                     // 招牌底
  box(18.6,.5,12.6, slab, 0,7.25,0, g);                          // 檐口线
  box(18.6,.4,12.6, slab, 0,2.3,0, g);                           // 裙房顶檐
  return g;
}

/* ==================== 简模（自 city.js 迁入，统一由本文件管理） ====================
 * 与上面五个地标不同，这里的 builder 不自造材质，而是接收 city.js 注入的两个东西：
 *   mt —— city.js 的 makeMat(pair, opt)；材质会登记进全局 registry，昼夜切换时自动换色
 *   C  —— city.js 的调色板（{ red, tileGrey, glowWarm, ... }）
 * 这样既把建模代码集中到 build.js，又不打断「昼夜自动换色」这条依赖。
 * 单位：场景单位（1 ≈ 70 m），每个 builder 原点在底部中心。
 * ================================================================================== */

// 立方体块（带阴影），返回 mesh
export function bx(g, w, h, d, m, x, y, z) {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), m);
  mesh.position.set(x, y, z);
  mesh.castShadow = true; mesh.receiveShadow = true;
  g.add(mesh);
  return mesh;
}

// 四棱攒尖/庑殿屋顶：y 为檐口底面高度（底贴在 y 处，不会悬空）。
// 顺序要紧：先 rotateY(45°) 把四棱锥转成边平行坐标轴的正方形，再 scale 拉伸长宽；
// 若先 scale 后旋转，w≠d 时四顶点会共线塌成一张平面。
export function roofPyramid(g, w, h, d, m, x, y, z) {
  const geo = new THREE.ConeGeometry(1, 1, 4);
  geo.rotateY(Math.PI / 4);
  geo.translate(0, 0.5, 0);
  geo.scale(w * 0.70710678, h, d * 0.70710678);
  geo.computeVertexNormals();
  const mesh = new THREE.Mesh(geo, m);
  mesh.position.set(x, y, z);
  mesh.castShadow = true; mesh.receiveShadow = true;
  g.add(mesh);
  return mesh;
}

/* 鼓楼：砖石台基 + 朱红木身 + 二重檐 */
export function buildGulou(mt, C) {
  const g = new THREE.Group();
  const stone = mt(C.stone), stone2 = mt(C.stone2);
  const red = mt(C.red), tile = mt(C.tileGrey), wood = mt(C.wood);
  const warm = mt(C.glowWarm, { glow: 1.1 });
  bx(g, 42, 10, 30, stone, 0, 5, 0);
  bx(g, 43, 1, 31, stone2, 0, 10.5, 0);          // 台基顶 11
  bx(g, 34, 11, 24, red, 0, 16.5, 0);            // 一层木身 11~22
  // 一层四角立柱 + 檐下回廊栏杆
  [[-16,-11],[16,-11],[16,11],[-16,11]].forEach(([x,z]) => bx(g, 1.0, 11, 1.0, wood, x, 16.5, z));
  bx(g, 35, 0.9, 1.0, stone2, 0, 11.6, 12.1); bx(g, 35, 0.9, 1.0, stone2, 0, 11.6, -12.1);
  bx(g, 1.0, 0.9, 25, stone2, 17.1, 11.6, 0); bx(g, 1.0, 0.9, 25, stone2, -17.1, 11.6, 0);
  roofPyramid(g, 40, 9.2, 30, tile, 0, 21.8, 0); // 一重檐底 21.8，尖顶 31.0
  bx(g, 26, 6.8, 18, red, 0, 27.9, 0);           // 二层木身 24.5~31.3（从屋顶坡面伸出）
  roofPyramid(g, 32, 8.5, 24, tile, 0, 31.0, 0); // 二重檐底 31.0
  bx(g, 15, 2.2, 0.4, warm, 0, 16.5, 12.1);
  bx(g, 15, 2.2, 0.4, warm, 0, 16.5, -12.1);
  bx(g, 11, 1.8, 0.4, warm, 0, 28, 9.05);
  bx(g, 11, 1.8, 0.4, warm, 0, 28, -9.05);
  bx(g, 0.4, 1.8, 11, warm, 13.1, 28, 0); bx(g, 0.4, 1.8, 11, warm, -13.1, 28, 0);
  return g;
}

/* 书院门：木牌坊 + 四隅小院 */
export function buildShuyuanmen(mt, C) {
  const g = new THREE.Group();
  const wood = mt(C.wood), tile = mt(C.tileGrey);
  const white = mt(C.white), red = mt(C.red), stone = mt(C.stone2);
  const warm = mt(C.glowWarm, { glow: 1.0 });
  // 牌坊两柱 + 柱础 + 上下两道梁枋
  [-3.2, 3.2].forEach((x) => {
    bx(g, 0.8, 8, 0.8, wood, x, 4, 0);
    bx(g, 1.2, 0.6, 1.2, stone, x, 0.3, 0);
  });
  bx(g, 9.5, 0.7, 1.0, wood, 0, 7.4, 0);
  bx(g, 8.6, 0.6, 0.9, wood, 0, 5.6, 0);
  bx(g, 11, 1.4, 2.6, tile, 0, 8.6, 0);          // 牌坊檐板顶 9.3
  roofPyramid(g, 11, 2.6, 3.2, tile, 0, 9.1, 0);
  bx(g, 4, 0.9, 0.3, red, 0, 6.4, 0.4);
  // 两侧小院：院墙压顶 + 正面立柱与暖窗
  [[-9, 1], [9, 1], [-9, -1], [9, -1]].forEach(([x, s]) => {
    bx(g, 7, 4.2, 6, white, x, 2.1, s * 7);      // 墙顶 4.2
    bx(g, 7.4, 0.5, 6.4, tile, x, 4.25, s * 7);  // 院墙压顶
    roofPyramid(g, 8, 2.2, 7, tile, x, 4.0, s * 7);
    bx(g, 0.6, 4, 0.6, wood, x - 2.6, 2, s * 7 + s * 3.1);
    bx(g, 0.6, 4, 0.6, wood, x + 2.6, 2, s * 7 + s * 3.1);
    bx(g, 4.6, 1.6, 0.3, warm, x, 2.2, s * 7 + s * 3.1);
  });
  return g;
}

/* 广仁寺：红墙金顶主殿 + 白塔 */
export function buildGuangrensi(mt, C) {
  const g = new THREE.Group();
  const red = mt(C.red), gold = mt(C.gold, { rough: 0.5, metal: 0.35 });
  const white = mt(C.white), wood = mt(C.wood), stone = mt(C.stone2);
  const warm = mt(C.glowWarm, { glow: 1.0 });
  bx(g, 30, 8, 20, red, 0, 4, 0);                // 墙顶 8
  // 主殿正面立柱 + 两侧暖窗
  [-11, -3.7, 3.7, 11].forEach((x) => bx(g, 0.8, 7, 0.8, wood, x, 3.5, 9.6));
  bx(g, 6, 2.2, 0.3, warm, -11, 3.6, 10.1); bx(g, 6, 2.2, 0.3, warm, 11, 3.6, 10.1);
  bx(g, 20, 1.2, 14, white, 0, 8.4, 0);          // 白台顶 9.0
  roofPyramid(g, 24, 4.8, 17, gold, 0, 8.8, 0);
  bx(g, 12, 5, 11, red, -13, 2.5, 7);            // 墙顶 5.0
  roofPyramid(g, 14, 3.8, 13, gold, -13, 4.8, 7);
  bx(g, 4, 1.8, 0.3, warm, -13, 2.6, 12.6);
  // 白塔：两级台基 + 塔身 + 塔刹宝珠
  const base0 = new THREE.Mesh(new THREE.CylinderGeometry(2.6, 3.0, 0.8, 12), stone);
  base0.position.set(10, 0.4, 8); base0.castShadow = true; g.add(base0);
  const base = new THREE.Mesh(new THREE.CylinderGeometry(2.2, 2.8, 1.6, 12), white);
  base.position.set(10, 1.2, 8); base.castShadow = true; g.add(base);
  const body = new THREE.Mesh(new THREE.CylinderGeometry(1.5, 2.1, 9, 12), white);
  body.position.set(10, 6.6, 8); body.castShadow = true; g.add(body);
  const top = new THREE.Mesh(new THREE.ConeGeometry(1.6, 3.2, 12), gold);
  top.position.set(10, 12.5, 8); top.castShadow = true; g.add(top);
  const pearl = new THREE.Mesh(new THREE.SphereGeometry(0.5, 10, 8), gold);
  pearl.position.set(10, 14.4, 8); pearl.castShadow = true; g.add(pearl);
  bx(g, 8, 2.4, 0.4, warm, 0, 3.4, 10.1);
  return g;
}

/* 小雁塔：13 层密檐 */
export function buildXiaoyanta(mt, C) {
  const g = new THREE.Group();
  const brick = mt({ day: 0xe0c9a6, night: 0x6b5b46 });
  const eave = mt(C.tileGrey), warm = mt(C.glowWarm, { glow: 0.9 });
  bx(g, 14, 2, 14, mt(C.stone), 0, 1, 0);
  // 基座前台阶
  bx(g, 9, 0.5, 1.6, mt(C.stone2), 0, 0.25, 7.4);
  bx(g, 7, 0.5, 1.6, mt(C.stone2), 0, 0.7, 7.0);
  let y = 2, w = 10;
  for (let i = 0; i < 13; i++) {
    const h = i === 0 ? 4.2 : 2.4;
    bx(g, w, h, w, brick, 0, y + h / 2, 0);
    if (i === 0) {
      bx(g, 2.2, 2.6, 0.3, warm, 0, y + h / 2, w / 2 + 0.1);
      bx(g, 2.2, 2.6, 0.3, warm, 0, y + h / 2, -w / 2 - 0.1);
    }
    bx(g, w + 1.1, 0.4, w + 1.1, eave, 0, y + h + 0.2, 0);
    y += h + 0.45;
    w *= 0.93;
  }
  const roofBase = y - 0.12;   // 咬住最上层塔檐
  roofPyramid(g, w + 2.2, 3.2, w + 2.2, eave, 0, roofBase, 0);
  const spire = new THREE.Mesh(new THREE.ConeGeometry(0.5, 3, 8), mt(C.gold, { metal: 0.4 }));
  spire.position.y = roofBase + 3.2 + 1.1; spire.castShadow = true; g.add(spire);
  const pearl = new THREE.Mesh(new THREE.SphereGeometry(0.4, 10, 8), mt(C.gold, { metal: 0.4 }));
  pearl.position.y = roofBase + 3.2 + 2.7; pearl.castShadow = true; g.add(pearl);
  return g;
}

/* 城隍庙：前后两殿 + 院墙 */
export function buildChenghuang(mt, C) {
  const g = new THREE.Group();
  const red = mt(C.red), tile = mt(C.tileGrey), stone = mt(C.stone);
  const wood = mt(C.wood), warm = mt(C.glowWarm, { glow: 1.0 });
  bx(g, 26, 1.2, 22, stone, 0, 0.6, 0);
  bx(g, 20, 7, 12, red, 0, 4.4, -3);             // 墙顶 7.9
  roofPyramid(g, 24, 4.8, 15, tile, 0, 7.7, -3);
  // 后殿正面立柱 + 暖窗
  [-8, 0, 8].forEach((x) => bx(g, 0.8, 6.4, 0.8, wood, x, 4.1, 3.1));
  bx(g, 6, 2.2, 0.3, warm, -5, 4.4, 3.1); bx(g, 6, 2.2, 0.3, warm, 5, 4.4, 3.1);
  bx(g, 14, 6, 8, red, 0, 3.6, 9);               // 墙顶 6.6
  roofPyramid(g, 17, 4.0, 10, tile, 0, 6.4, 9);
  [-4.5, 4.5].forEach((x) => bx(g, 0.7, 5.4, 0.7, wood, x, 3.3, 13.1));
  bx(g, 6, 2, 0.3, warm, 0, 3, 13.1);
  // 院墙 + 压顶
  [[0, -11, 26, 1], [0, 11, 26, 1], [-13, 0, 1, 22], [13, 0, 1, 22]].forEach(([x, z, w, d]) => {
    bx(g, w, 3.4, d, red, x, 1.7, z);
    bx(g, w + 0.3, 0.4, d + 0.3, tile, x, 3.4, z);
  });
  return g;
}

/* 清真大寺：礼拜殿 + 木塔 + 院墙 */
export function buildQingzhensi(mt, C) {
  const g = new THREE.Group();
  const white = mt(C.white), tile = mt(C.tileGrey), red = mt(C.red);
  const wood = mt(C.wood), warm = mt(C.glowWarm, { glow: 1.0 });
  bx(g, 30, 1, 26, mt(C.stone2), 0, 0.5, 0);
  bx(g, 16, 6.5, 10, white, 0, 3.6, -4);         // 墙顶 6.85
  roofPyramid(g, 19, 5.0, 13, tile, 0, 6.7, -4);
  [-6, 0, 6].forEach((x) => bx(g, 0.7, 6, 0.7, wood, x, 3.3, 1.1));
  bx(g, 10, 5, 7, white, -11, 2.9, 6);           // 墙顶 5.4
  roofPyramid(g, 12, 3.8, 9, tile, -11, 5.2, 6);
  bx(g, 4, 1.8, 0.3, warm, -11, 2.9, 9.6);
  bx(g, 4, 9, 4, wood, 8, 4.5, 7);               // 墙顶 9.0
  roofPyramid(g, 6, 3.4, 6, tile, 8, 8.8, 7);
  bx(g, 1.6, 2.2, 0.2, warm, 8, 5.5, 9.05);
  bx(g, 9, 2, 0.3, warm, 0, 3, 1.2);
  [[0, -13, 30, 1], [0, 13, 30, 1], [-15, 0, 1, 26], [15, 0, 1, 26]].forEach(([x, z, w, d]) => {
    bx(g, w, 3, d, red, x, 1.5, z);
    bx(g, w + 0.3, 0.4, d + 0.3, tile, x, 3, z);
  });
  return g;
}

/* 西部之光电视塔（原点在底部中心） */
export function buildTvTower(mt, C) {
  const g = new THREE.Group();
  const shaftM = mt({ day: 0xe9e5dc, night: 0x5b6b80 }, { rough: 0.8 });
  const podM = mt({ day: 0xd7e3ea, night: 0x3d5a7a }, { rough: 0.4, metal: 0.2 });
  const goldM = mt(C.gold, { rough: 0.4, metal: 0.4 });
  const base = new THREE.Mesh(new THREE.CylinderGeometry(1.1, 1.4, 0.6, 16), mt(C.stone));
  base.position.y = 0.3; g.add(base);
  const s1 = new THREE.Mesh(new THREE.CylinderGeometry(0.36, 0.72, 7.0, 20), shaftM);
  s1.position.y = 4.0; s1.castShadow = true; g.add(s1);
  const pod = new THREE.Mesh(new THREE.SphereGeometry(1.25, 24, 16), podM);
  pod.scale.y = 0.58; pod.position.y = 7.7; pod.castShadow = true; g.add(pod);
  const band = new THREE.Mesh(new THREE.CylinderGeometry(1.12, 1.12, 0.32, 24),
    mt(C.strip, { glow: 1.6, emissiveColor: 0xffd27a }));
  band.position.y = 7.7; g.add(band);
  const s2 = new THREE.Mesh(new THREE.CylinderGeometry(0.14, 0.3, 3.6, 14), shaftM);
  s2.position.y = 10.2; s2.castShadow = true; g.add(s2);
  const top = new THREE.Mesh(new THREE.ConeGeometry(0.14, 2.4, 10), goldM);
  top.position.y = 13.1; g.add(top);
  return g;
}

/* 西北大学长安校区：红顶教学楼 + 钟楼图书馆 + 操场跑道 */
export function buildCampus(mt, C) {
  const g = new THREE.Group();
  const lawn = mt(C.campusLawn, { rough: 1 });
  const wall = mt({ day: 0xf5efe2, night: 0x59697e });
  const roofM = mt({ day: 0xb24735, night: 0x6b332b }, { rough: 0.85 });
  const stone = mt(C.plaza);
  const trackM = mt(C.track, { rough: 0.95 });
  const gold = mt(C.gold, { glow: 0.8 });
  const warm = mt(C.glowWarm, { glow: 0.8 });

  bx(g, 23.5, 0.12, 17.5, stone, 0, 0.06, 0);
  bx(g, 22.8, 0.14, 16.8, lawn, 0, 0.08, 0);
  bx(g, 1.2, 0.03, 15.5, stone, -1.5, 0.16, 0);
  bx(g, 19, 0.03, 1.1, stone, -1.5, 0.16, -0.5);

  // 图书馆 + 钟楼
  bx(g, 7.2, 1.8, 3.0, wall, -2.5, 1.05, -5.6);           // 墙顶 1.95
  roofPyramid(g, 7.8, 0.9, 3.6, roofM, -2.5, 1.85, -5.6);
  bx(g, 2.0, 4.4, 2.0, wall, -2.5, 2.35, -5.6);           // 钟楼墙顶 4.55
  bx(g, 1.4, 0.45, 0.12, gold, -2.5, 3.5, -4.54);
  roofPyramid(g, 2.6, 1.1, 2.6, roofM, -2.5, 4.45, -5.6);

  // 两侧对称红顶教学楼（带正面暖窗）
  [-8.2, -5.4, 2.6].forEach((x) => {
    [-2.4, 2.6].forEach((z) => {
      bx(g, 2.3, 1.15, 2.6, wall, x, 0.72, z);            // 墙顶 1.295
      roofPyramid(g, 2.7, 0.65, 3.0, roofM, x, 1.2, z);
      bx(g, 1.6, 0.5, 0.18, warm, x, 0.72, z + 1.3);
    });
  });

  // 红色跑道圆环 + 绿茵场
  const ringShape = new THREE.Shape();
  ringShape.absellipse(0, 0, 3.6, 2.7, 0, Math.PI * 2, false, 0);
  const hole = new THREE.Path();
  hole.absellipse(0, 0, 2.85, 1.95, 0, Math.PI * 2, true, 0);
  ringShape.holes.push(hole);
  const trackGeo = new THREE.ShapeGeometry(ringShape, 40);
  trackGeo.rotateX(-Math.PI / 2);
  const trackMesh = new THREE.Mesh(trackGeo, trackM);
  trackMesh.position.set(7.4, 0.175, 0.8);
  trackMesh.receiveShadow = true;
  g.add(trackMesh);

  const fieldGeo = new THREE.CircleGeometry(1, 36);
  fieldGeo.scale(2.85, 1.95, 1);
  fieldGeo.rotateX(-Math.PI / 2);
  const field = new THREE.Mesh(fieldGeo, mt({ day: 0x7fb86a, night: 0x2c5a45 }));
  field.position.set(7.4, 0.18, 0.8);
  g.add(field);
  [-0.8, 0, 0.8].forEach((dz) => {
    bx(g, 3.4, 0.01, 0.06, wall, 7.4, 0.19, 0.8 + dz);
  });

  const dome = new THREE.Mesh(new THREE.SphereGeometry(1.4, 20, 12, 0, Math.PI * 2, 0, Math.PI / 2), wall);
  dome.position.set(6.8, 0.6, 6.2); dome.castShadow = true; g.add(dome);
  bx(g, 3.2, 0.6, 3.2, wall, 6.8, 0.4, 6.2);
  return g;
}

/* 西安北站：高铁候车大厅 + 大挑檐屋盖 + 站前广场 */
export function buildNorthStation(mt, C) {
  const g = new THREE.Group();
  const white = mt(C.white), glass = mt(C.glass, { rough: 0.3, metal: 0.15 });
  const stone = mt(C.stone2), warm = mt(C.glowWarm, { glow: 1.0 });
  bx(g, 34, 0.15, 18, mt(C.plaza), 0, 0.075, 0);                 // 站前广场
  bx(g, 26, 6, 10, white, 0, 3.0, 0);                            // 候车大厅
  bx(g, 27, 1.1, 11, stone, 0, 6.0, 0);                           // 屋盖压顶
  roofPyramid(g, 30, 2.4, 13, mt(C.tileGrey), 0, 6.3, 0);        // 大跨度挑檐屋盖
  bx(g, 22, 3.2, 0.25, glass, 0, 3.2, 5.1);                       // 正面玻璃幕墙
  bx(g, 10, 0.5, 3.2, stone, 0, 2.6, 6.6);                        // 入口雨棚
  [-9, -3, 3, 9].forEach((x) => bx(g, 0.6, 2.6, 0.6, stone, x, 1.3, 5.6)); // 雨棚立柱
  bx(g, 6, 2.6, 0.3, warm, 0, 1.8, 5.15);                         // 入口暖门
  bx(g, 6, 4.5, 8, white, -16, 2.25, 0); bx(g, 6, 4.5, 8, white, 16, 2.25, 0); // 两侧连廊
  return g;
}

/* 西安火车站：对称站房 + 坡屋顶 + 站前雨棚 */
export function buildRailStation(mt, C) {
  const g = new THREE.Group();
  const white = mt(C.white), tile = mt(C.tileGrey), stone = mt(C.stone2);
  const red = mt(C.red), warm = mt(C.glowWarm, { glow: 1.0 });
  bx(g, 26, 1, 16, stone, 0, 0.5, 0);                             // 台基
  bx(g, 16, 6, 10, white, 0, 3.5, 0);                             // 主楼
  roofPyramid(g, 19, 2.6, 12, tile, 0, 6.5, 0);                   // 主楼坡屋顶
  bx(g, 8, 4.5, 8, white, -12, 2.25, 0); bx(g, 8, 4.5, 8, white, 12, 2.25, 0); // 两翼
  roofPyramid(g, 10, 1.8, 10, tile, -12, 4.5, 0); roofPyramid(g, 10, 1.8, 10, tile, 12, 4.5, 0);
  bx(g, 5, 2.2, 4, red, 0, 7.2, 0);                               // 中央门楼
  roofPyramid(g, 6.5, 1.6, 5.5, tile, 0, 8.3, 0);
  bx(g, 12, 0.5, 3.4, stone, 0, 2.6, 6.6);                         // 站前雨棚
  [-4.5, 0, 4.5].forEach((x) => bx(g, 0.6, 2.2, 0.6, stone, x, 1.1, 6.0));
  bx(g, 6, 2.2, 0.3, warm, 0, 2.0, 5.1);
  bx(g, 4, 1.8, 0.3, warm, -12, 2.4, 4.1); bx(g, 4, 1.8, 0.3, warm, 12, 2.4, 4.1);
  return g;
}

/* 咸阳国际机场：航站楼 + 塔台 + 跑道 */
export function buildAirport(mt, C) {
  const g = new THREE.Group();
  const white = mt(C.white), glass = mt(C.glass, { rough: 0.3, metal: 0.15 });
  const stone = mt(C.stone2), gold = mt(C.gold, { metal: 0.4 });
  const runway = mt({ day: 0x6b7280, night: 0x37404c }, { rough: 0.95 });
  // 停机坪 + 航站楼
  bx(g, 24, 0.12, 16, stone, 0, 0.06, 0);
  bx(g, 16, 3.5, 7, white, -2, 1.9, 0);
  roofPyramid(g, 19, 1.6, 9, mt(C.tileGrey), -2, 3.6, 0);
  bx(g, 13, 2, 0.25, glass, -2, 2.0, 3.6);
  // 塔台：塔身 + 驾驶舱 + 顶锥
  const shaft = new THREE.Mesh(new THREE.CylinderGeometry(0.7, 1.0, 6, 12), white);
  shaft.position.set(9, 3.0, 2); shaft.castShadow = true; g.add(shaft);
  const pod = new THREE.Mesh(new THREE.SphereGeometry(1.5, 18, 12), glass);
  pod.scale.y = 0.62; pod.position.set(9, 6.4, 2); pod.castShadow = true; g.add(pod);
  const cap = new THREE.Mesh(new THREE.ConeGeometry(0.9, 1.4, 12), gold);
  cap.position.set(9, 7.9, 2); cap.castShadow = true; g.add(cap);
  // 跑道 + 中线
  bx(g, 30, 0.08, 2.6, runway, 0, 0.05, -6.5);
  for (let i = -6; i <= 6; i++) bx(g, 1.6, 0.02, 0.25, mt(C.plaza), i * 2.2, 0.11, -6.5);
  return g;
}

/* 永宁门（南门）：两侧城墙 + 台基 + 双重门楼 */
export function buildYongningmen(mt, C) {
  const g = new THREE.Group();
  const stone = mt(C.stone2), red = mt(C.red), tile = mt(C.tileGrey);
  const wood = mt(C.wood), warm = mt(C.glowWarm, { glow: 1.0 });
  bx(g, 34, 3, 2, stone, 0, 1.5, 0);                                 // 两侧城墙段
  bx(g, 12, 4, 9, stone, 0, 2, 0);                                  // 城门台基
  bx(g, 4, 2.4, 0.3, mt(C.signDark), 0, 1.6, 4.55);                  // 门洞暗部
  bx(g, 7, 3.2, 6, red, 0, 5.6, 0);                                 // 一层门楼
  roofPyramid(g, 10, 2.6, 8, tile, 0, 7.2, 0);                      // 一重檐
  bx(g, 4.6, 2.2, 4, red, 0, 9.3, 0);                               // 二层门楼
  roofPyramid(g, 7, 2.2, 6, tile, 0, 10.4, 0);                      // 二重檐
  bx(g, 0.7, 3.2, 0.7, wood, -3.2, 5.6, 3.1); bx(g, 0.7, 3.2, 0.7, wood, 3.2, 5.6, 3.1);
  bx(g, 3.2, 1.6, 0.3, warm, 0, 5.6, 3.1);
  return g;
}

/* 大明宫遗址：两层殿基台 + 残存宫门 + 角楼台 */
export function buildDaminggong(mt, C) {
  const g = new THREE.Group();
  const stone = mt(C.stone2), white = mt(C.white), tile = mt(C.tileGrey);
  bx(g, 22, 0.8, 16, mt(C.plaza), 0, 0.4, 0);                       // 前广场
  bx(g, 18, 0.9, 13, stone, 0, 1.25, 0);                            // 下层殿基
  bx(g, 14, 0.9, 10, stone, 0, 2.15, 0);                            // 上层殿基
  bx(g, 8, 2.6, 5, white, 0, 3.9, 0);                               // 残存宫门
  roofPyramid(g, 10, 2.0, 7, tile, 0, 5.2, 0);
  [[-8.5, -5.5], [8.5, -5.5], [-8.5, 5.5], [8.5, 5.5]].forEach(([x, z]) =>
    bx(g, 2.2, 1.4, 2.2, stone, x, 3.2, z));                        // 四角角楼台
  return g;
}

/* 大唐芙蓉园：主殿 + 湖面 + 侧亭 */
export function buildFurongyuan(mt, C) {
  const g = new THREE.Group();
  const white = mt(C.white), tile = mt(C.tileGreen), wood = mt(C.wood);
  const water = mt(C.water), stone = mt(C.stone2), warm = mt(C.glowWarm, { glow: 0.9 });
  bx(g, 20, 0.12, 13, water, 0, 0.06, 0);                           // 湖面
  bx(g, 12, 0.5, 2, stone, 0, 0.25, 3.5);                            // 湖岸步道
  bx(g, 9, 3.6, 6, white, 0, 2.1, 3.5);                             // 主殿
  roofPyramid(g, 12, 2.6, 8, tile, 0, 3.9, 3.5);
  bx(g, 5, 2, 0.3, warm, 0, 2.2, 6.55);
  bx(g, 3, 2.6, 3, wood, -7, 1.5, -2);                              // 侧亭
  roofPyramid(g, 4.4, 1.6, 4.4, tile, -7, 2.8, -2);
  return g;
}

/* 永兴坊：牌坊门 + 两排仿唐排面 */
export function buildYongxingfang(mt, C) {
  const g = new THREE.Group();
  const wood = mt(C.wood), white = mt(C.white), tile = mt(C.tileRed);
  const warm = mt(C.glowWarm, { glow: 1.0 }), stone = mt(C.stone2);
  bx(g, 16, 0.12, 14, stone, 0, 0.06, 0);                          // 坊内地坪
  // 牌坊
  bx(g, 0.8, 4.2, 0.8, wood, -3.4, 2.1, 6); bx(g, 0.8, 4.2, 0.8, wood, 3.4, 2.1, 6);
  bx(g, 8, 0.8, 1, wood, 0, 4.0, 6);
  roofPyramid(g, 9, 1.4, 2.2, tile, 0, 4.4, 6);
  // 两排排面
  [-5.5, 5.5].forEach((x) => {
    bx(g, 3.2, 3.2, 10, white, x, 1.6, -1);
    roofPyramid(g, 3.8, 1.6, 11, tile, x, 3.2, -1);
    bx(g, 2.4, 1.4, 0.25, warm, x, 1.8, 4.05);
    bx(g, 2.4, 1.4, 0.25, warm, x, 1.8, -6.05);
  });
  return g;
}

/* 大兴善寺：山门 + 大殿 + 两侧配殿 */
export function buildXingshansi(mt, C) {
  const g = new THREE.Group();
  const red = mt(C.red), white = mt(C.white), tile = mt(C.tileGrey);
  const wood = mt(C.wood), warm = mt(C.glowWarm, { glow: 1.0 });
  bx(g, 16, 0.6, 14, mt(C.plaza), 0, 0.3, 0);                       // 寺院地坪
  bx(g, 5, 2.6, 3, red, 0, 1.9, 5);                                 // 山门
  roofPyramid(g, 6.6, 1.6, 4.2, tile, 0, 3.2, 5);
  bx(g, 10, 4.4, 7, white, 0, 2.6, 0);                              // 大殿
  roofPyramid(g, 13, 2.6, 9, tile, 0, 4.8, 0);
  bx(g, 6, 2, 0.3, warm, 0, 2.6, 3.55);
  [-7, 7].forEach((x) => { bx(g, 4, 3, 5, white, x, 1.8, 0); roofPyramid(g, 5, 1.6, 6, tile, x, 3.3, 0); });
  bx(g, 0.7, 2.6, 0.7, wood, -3.4, 1.9, 5); bx(g, 0.7, 2.6, 0.7, wood, 3.4, 1.9, 5);
  return g;
}

/* 青龙寺：大殿 + 密檐小塔 + 配殿 */
export function buildQinglongsi(mt, C) {
  const g = new THREE.Group();
  const white = mt(C.white), tile = mt(C.tileGrey), stone = mt(C.stone2);
  const wood = mt(C.wood), warm = mt(C.glowWarm, { glow: 0.9 });
  bx(g, 16, 0.6, 14, mt(C.plaza), 0, 0.3, 0);
  bx(g, 9, 4, 7, white, 0, 2.4, 0);                                 // 大殿
  roofPyramid(g, 11, 2.4, 9, tile, 0, 4.4, 0);
  bx(g, 5, 2, 0.3, warm, 0, 2.4, 3.55);
  bx(g, 4, 3, 5, white, -6, 1.8, 0); roofPyramid(g, 5, 1.6, 6, tile, -6, 3.3, 0);
  // 密檐小塔（多层叠涩）
  let y = 0.6;
  for (let i = 0; i < 5; i++) {
    const w = 3 - i * 0.35;
    bx(g, w, 0.8, w, stone, 6, y + 0.4, 0);
    bx(g, w + 0.3, 0.18, w + 0.3, tile, 6, y + 0.85, 0);
    y += 0.85;
  }
  const fin = new THREE.Mesh(new THREE.ConeGeometry(0.5, 1.2, 8), mt(C.gold));
  fin.position.set(6, y + 0.6, 0); fin.castShadow = true; g.add(fin);
  return g;
}

/* 兴庆宫公园：湖面 + 主殿 + 湖岸亭 */
export function buildXingqinggong(mt, C) {
  const g = new THREE.Group();
  const water = mt(C.water), white = mt(C.white), tile = mt(C.tileGreen);
  const wood = mt(C.wood), stone = mt(C.stone2);
  bx(g, 20, 0.12, 13, water, 0, 0.06, 0);                            // 兴庆湖
  bx(g, 11, 3.2, 5, white, 0, 1.9, 4);                              // 临湖主殿
  roofPyramid(g, 13, 2.4, 7, tile, 0, 3.5, 4);
  bx(g, 3.4, 2.4, 3.4, wood, -7, 1.4, -2);                          // 湖岸亭
  roofPyramid(g, 4.6, 1.6, 4.6, tile, -7, 2.6, -2);
  bx(g, 6, 0.4, 1.6, stone, 5, 0.2, -3);                            // 曲岸步道
  return g;
}

/* 曲江池遗址公园：大面积水面 + 湖心亭 */
export function buildQujiangchi(mt, C) {
  const g = new THREE.Group();
  const water = mt(C.water), wood = mt(C.wood), gold = mt(C.gold);
  const stone = mt(C.stone2), grass = mt(C.grassDeep);
  bx(g, 22, 0.12, 14, water, 0, 0.06, 0);                            // 曲江水面
  bx(g, 8, 0.5, 3, stone, 0, 0.25, -4);                             // 湖岸
  bx(g, 3.6, 2.6, 3.6, wood, 0, 1.6, -4);                            // 岸边亭
  roofPyramid(g, 5, 1.8, 5, gold, 0, 2.9, -4);
  bx(g, 5, 0.3, 2, grass, 7, 0.15, 3);                              // 湖心小岛
  return g;
}

/* 回民街（北院门）：牌坊 + 两排小吃排面 + 灯笼 */
export function buildHuiminjie(mt, C) {
  const g = new THREE.Group();
  const wood = mt(C.wood), white = mt(C.white), tile = mt(C.tileGrey);
  const warm = mt(C.glowWarm, { glow: 1.1 }), lantern = mt(C.lantern, { glow: 0.9 });
  bx(g, 16, 0.12, 14, mt(C.plaza), 0, 0.06, 0);
  bx(g, 0.8, 4, 0.8, wood, -3.2, 2, 6); bx(g, 0.8, 4, 0.8, wood, 3.2, 2, 6);
  bx(g, 7.6, 0.8, 1, wood, 0, 3.8, 6);
  roofPyramid(g, 9, 1.4, 2.2, tile, 0, 4.2, 6);
  [-5.5, 5.5].forEach((x) => {
    bx(g, 3.2, 3.2, 11, white, x, 1.6, -1);
    roofPyramid(g, 3.8, 1.6, 12, tile, x, 3.2, -1);
    bx(g, 2.4, 1.5, 0.25, warm, x, 1.8, 4.55);
    [-4, 0, 4].forEach((z) => bx(g, 0.7, 0.7, 0.7, lantern, x, 3.4, z)); // 沿街灯笼
  });
  return g;
}

/* 秦始皇兵马俑：坑体 + 俑阵 + 步道 */
export function buildBingmayong(mt, C) {
  const g = new THREE.Group();
  const stone = mt(C.stone2), pit = mt(C.signDark);
  const figure = mt(C.stone), warm = mt(C.glowWarm, { glow: 0.6 });
  bx(g, 20, 0.15, 16, stone, 0, 0.075, 0);                           // 坑台
  bx(g, 17, 0.1, 13, pit, 0, 0.2, 0);                                // 坑底
  // 俑阵：两排俑方块
  for (let r = -2; r <= 2; r++) {
    for (let c = -3; c <= 3; c++) {
      bx(g, 0.7, 1.1, 0.7, figure, c * 1.6, 0.75, r * 2.0);
    }
  }
  bx(g, 20, 0.3, 1.6, mt(C.plaza), 0, 0.15, 8);                      // 参观步道
  return g;
}

/* 华清宫：高台行宫 + 主殿 + 侧亭 + 温泉池 */
export function buildHuaqingchi(mt, C) {
  const g = new THREE.Group();
  const stone = mt(C.stone2), red = mt(C.red), tile = mt(C.tileRed);
  const white = mt(C.white), water = mt(C.water), wood = mt(C.wood);
  bx(g, 20, 0.12, 15, mt(C.grassDeep), 0, 0.06, 0);                 // 院落地坪
  bx(g, 16, 1.2, 12, stone, 0, 0.6, 0);                               // 高台基
  bx(g, 10, 3.6, 7, red, 0, 3.0, 0);                                 // 主殿
  roofPyramid(g, 13, 2.6, 9, tile, 0, 4.8, 0);
  bx(g, 6, 2, 0.3, mt(C.glowWarm, { glow: 1.0 }), 0, 3.0, 3.55);
  bx(g, 3.4, 2.4, 3.4, wood, -7, 1.8, 3);                            // 侧亭
  roofPyramid(g, 4.6, 1.6, 4.6, tile, -7, 3.0, 3);
  bx(g, 5, 0.1, 4, water, 6, 0.2, -3);                                // 温泉池
  return g;
}
