/**
 * city.js — 「长安沙盘 · 大学生西安游览指南」场景装配
 * =============================================================================
 * 职责划分：所有建筑/地标模型都在 build.js；本文件只负责「搭场景」——
 * 地形、道路、水系、街区、灯光、天空与昼夜/天气控制、地铁线路、相机与交互。
 *
 *   0. 经纬度 → 沙盘坐标投影（BOUNDS / GEO / project）
 *   1. 材质 registry：一个材质登记昼夜两套颜色，切换时批量换色（makeMat）
 *   2. 调色板 C 与旧模型（build.js 里五个地标）的颜色接管（adoptModel / repaintLegacy）
 *   3. 工具函数：随机数、贴图、地块与路面几何、边缘线、山体噪声
 *   4. 地铁线路数据（METRO_LINES，8 条，纯示意）
 *   5. createCity()：渲染器 → 天空穹顶 → 光照 → 底座与地形起伏 → 道路网与桥梁
 *      → 路灯与路口广场 → 城墙 → 建筑白模与街区肌理 → 树木 → 山脊
 *      → 地标摆放 → 地铁 → 昼夜与天气应用 → 降水 → 动画循环
 *
 * 对外导出：createCity(container, opts)
 *   opts.hour    初始时刻（0–24，含小数）
 *   opts.weather 初始天气档位（见 weather.js PRESETS）
 * 返回对象的 API：setHour / play / pause / setWeather / focus / dispose ...
 * =============================================================================
 */

import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { LANDMARKS } from './data.js?v=9';
import {
  buildZhonglou, buildShaanxiMuseum, buildDayanta, buildTangMall, buildMixc,
  buildGulou, buildShuyuanmen, buildGuangrensi, buildXiaoyanta,
  buildChenghuang, buildQingzhensi, buildTvTower, buildCampus,
  buildNorthStation, buildRailStation, buildAirport,
  buildYongningmen, buildDaminggong, buildFurongyuan, buildYongxingfang,
  buildXingshansi, buildQinglongsi, buildXingqinggong, buildQujiangchi,
  buildHuiminjie, buildBingmayong, buildHuaqingchi,
  bx, roofPyramid,
} from './build.js?v=12';

export const U = 50;        // 1 沙盘单位 = 50 米（水平）
export const EXAG = 12;

/* ============================ 0. 经纬度与范围 ============================ */
export const BOUNDS = { west: 108.882, east: 109.002, south: 34.178, north: 34.282 };

export const GEO = {
  zhonglou:   [34.26107, 108.94504],   // 钟楼
  shxbm:      [34.22520, 108.95190],   // 陕西历史博物馆
  dayanta:    [34.22460, 108.95920],   // 大雁塔
  bhc:        [34.21250, 108.95940],   // 大唐不夜城（步行街中段）
  mixc:       [34.19588, 108.94950],   // 万象城（长安南路 2899 号，电视塔旁）
  gulou:      [34.26160, 108.94150],   // 鼓楼
  shuyuanmen: [34.25450, 108.94480],   // 书院门
  guangrensi: [34.27200, 108.92040],   // 广仁寺
  xiaoyanta:  [34.24360, 108.94030],   // 小雁塔
  chenghuang: [34.26400, 108.94180],   // 城隍庙
  qingzhensi: [34.26230, 108.93960],   // 化觉巷清真大寺
  tv:         [34.19780, 108.94720],   // 西部之光电视塔（万象城西北侧一路之隔）
  nwu:        [34.18950, 108.90750],   // 西北大学长安校区（沙盘左下角示意位）
  xb:         [34.27600, 108.93500],   // 西安北站（北郊示意位）
  rail:       [34.27000, 108.99500],   // 西安火车站（东北示意位）
  airport:    [34.27200, 108.88800],   // 西安咸阳国际机场（西北示意位）
  yongningmen:[34.25430, 108.94200],   // 永宁门（明城墙正南门）
  daminggong: [34.28050, 108.96200],   // 大明宫国家遗址公园（北郊示意位）
  furongyuan: [34.21650, 108.97180],   // 大唐芙蓉园（曲江）
  yongxingfang:[34.26220, 108.96550],  // 永兴坊（中山门内）
  xingshansi: [34.22350, 108.94100],   // 大兴善寺（小寨）
  qinglongsi: [34.22450, 108.98250],   // 青龙寺（铁炉庙）
  xingqinggong:[34.24700, 108.97250],  // 兴庆宫公园
  qujiangchi: [34.20750, 108.97750],   // 曲江遗址公园
  huiminjie:  [34.26190, 108.94000],   // 回民街（北院门）
  bingmayong: [34.21000, 108.99800],   // 秦始皇兵马俑（临潼东示意位）
  huaqingchi: [34.23500, 108.99900],   // 华清宫（临潼东示意位）
};

const WALL = { south: 34.2490, north: 34.2732, west: 108.9228, east: 108.9675 };

export const EXTRA_SPOTS = [
  { id: 'gulou', name: '鼓楼', sub: '回民街口 · 明代', simple: true,
    note: '和钟楼是一对（晨钟暮鼓），北面就是回民街入口。楼下有星巴克和一堆小吃摊，是逛回坊的起点。',
    photo:'photos/gulou.jpg' },
  { id: 'shuyuanmen', name: '书院门', sub: '碑林 · 牌坊古街', simple: true,
    note: '书院门是关中书院门前的一条街，青石板路两侧卖字画、印章、毛笔，是西安最有书卷气的一段。',
    photo:'photos/shuyuanmen.jpg' },
  { id: 'guangrensi', name: '广仁寺', sub: '城墙西北角 · 藏传佛教', simple: true,
    note: '陕西唯一的藏传佛教寺院，绿度母殿、金瓦屋顶和白色佛塔很有辨识度，红墙外面就是环城公园。',
    photo:'photos/guangrensi.jpg' },
  { id: 'xiaoyanta', name: '小雁塔', sub: '荐福寺 · 唐代密檐塔', simple: true,
    note: '比大雁塔更秀气的唐塔，13 层密檐，塔身曾在地震中裂开又复合，现在和西安博物院在一起。',
    photo:'photos/xiaoyanta.jpg' },
  { id: 'chenghuang', name: '城隍庙', sub: '西大街 · 明代庙宇', simple: true,
    note: '明代城隍庙，现在前面是热闹的小商品街，庙里还能看到老戏台和牌楼。',
    photo:'photos/chenghuang.jpg' },
  { id: 'qingzhensi', name: '化觉巷清真大寺', sub: '回坊 · 中式清真寺', simple: true,
    note: '藏在回民街巷子里的老清真寺，院子是中式四合院格局，礼拜殿却是伊斯兰做法，很特别。',
    photo:'photos/qingzhensi.jpg' },
  { id: 'nwu', name: '西北大学', sub: '长安校区 · 校园', simple: true, campus: true,
    note: '西北大学是国家"双一流"建设高校。长安校区是本科生主校区，图书馆钟楼、红顶教学楼群和大操场是校园标志。',
    points: [
      '校园看点：图书馆钟楼、红顶教学楼群、标准田径场，校园绿化很好，春天樱花大道很出片。',
      '沙盘位置说明：长安校区实际在长安区郭杜教育科技产业开发区，离城墙景区较远；为了方便和市区景点放在同一张沙盘上看，这里按展示效果放在左下角并适当拉近了距离（非真实比例位置）。',
      '交通参考（按真实校区）：可乘地铁 2 号线到韦曲南站后换乘公交，或乘多路公交到西北大学长安校区站下车。',
    ], photo:'photos/nwu.jpg' },
  { id: 'xb', name: '西安北站', sub: '高铁枢纽 · 北郊', simple: true,
    note: '徐兰、西银、西渝等高铁的始发终到站，地铁 2 号线、14 号线直达，是外地同学来西安最主要的铁路门户。沙盘放在北侧示意位，非真实比例。',
    photo:'photos/xb.jpg' },
  { id: 'rail', name: '西安火车站', sub: '普速枢纽 · 老城东北', simple: true,
    note: '陇海、侯西等普速列车主要停靠站，离明城墙东北角不远，地铁 4 号线可达。沙盘放在东北示意位，非真实比例。',
    photo:'photos/rail.jpg' },
  { id: 'airport', name: '咸阳国际机场', sub: '航空枢纽 · 西北远郊', simple: true,
    note: '西安咸阳国际机场 T2/T3 航站楼，机场城际线连接北站与市区，航班进出西安的门户。实际在咸阳方向远郊，沙盘放在西北角示意位，非真实比例。',
    photo:'photos/airport.jpg' },
  { id: 'yongningmen', name: '永宁门', sub: '明城墙 · 正南门', simple: true,
    note: '西安明城墙的正南门，也是现存最完整的城门，有箭楼、瓮城和吊桥，夜间灯光与城墙灯会很出片，是登城墙散步的热门起点。',
    photo:'photos/yongningmen.jpg' },
  { id: 'daminggong', name: '大明宫遗址', sub: '北郊 · 唐代宫殿遗址', simple: true,
    note: '盛唐大明宫的国家遗址公园，含元殿、丹凤门等仅存殿基夯土遗址，园内有复原沙盘和遗址博物馆，适合傍晚散步看城景。',
    photo:'photos/daminggong.jpg' },
  { id: 'furongyuan', name: '大唐芙蓉园', sub: '曲江 · 仿唐园林', simple: true,
    note: '在唐代曲江芙蓉园旧址上复原的大型仿唐园林，紫云楼、湖景与夜间灯光演出是看点，和大雁塔、不夜城同在曲江片区可串联。',
    photo:'photos/furongyuan.jpg' },
  { id: 'yongxingfang', name: '永兴坊', sub: '城东 · 美食坊市', simple: true,
    note: '中山门里的仿唐美食坊市，陕西各地小吃一条街，"摔碗酒"和各地市县区特色档口很出名，适合晚上来吃逛。',
    photo:'photos/yongxingfang.jpg' },
  { id: 'xingshansi', name: '大兴善寺', sub: '小寨 · 唐代古刹', simple: true,
    note: '始建于西晋、兴盛于唐的密宗祖庭，就在小寨闹市区里，香火很旺，素斋和院落幽静，距陕西历史博物馆不远。',
    photo:'photos/xingshansi.jpg' },
  { id: 'qinglongsi', name: '青龙寺', sub: '铁炉庙 · 密宗祖庭', simple: true,
    note: '唐代密宗寺院，日本空海和尚曾在此学法，春天的樱花和庭院很有名，寺内有空海纪念堂，位于城东南乐游原上。',
    photo:'photos/qinglongsi.jpg' },
  { id: 'xingqinggong', name: '兴庆宫公园', sub: '城东 · 唐兴庆宫苑', simple: true,
    note: '在唐长安兴庆宫旧址上建成的城市公园，湖面开阔，有沉香亭、花萼相辉楼等复原建筑，是本地人休闲划船的老公园。',
    photo:'photos/xingqinggong.jpg' },
  { id: 'qujiangchi', name: '曲江遗址公园', sub: '东南 · 曲江水面', simple: true,
    note: '曲江池遗址公园，沿曲江水面形成的开放式生态园林，环湖步道、亭台和夜景灯光免费开放，紧挨着大唐芙蓉园南侧。',
    photo:'photos/qujiangchi.jpg' },
  { id: 'huiminjie', name: '回民街', sub: '回坊 · 美食步行街', simple: true,
    note: '鼓楼北侧的北回坊片区，西安最知名的美食步行街：羊肉泡馍、肉夹馍、甑糕、镜糕、酸梅汤扎堆，傍晚后人最多，注意错峰。',
    photo:'photos/huiminjie.jpg' },
  { id: 'bingmayong', name: '秦始皇兵马俑', sub: '临潼 · 世界文化遗产', simple: true,
    note: '秦始皇陵陪葬俑坑，世界第八大奇迹，一、二、三号坑出土的陶俑军阵是西安最硬核的景点。实际在临潼区东约 30 公里，沙盘放在东边缘示意位，非真实比例。',
    photo:'photos/bingmayong.jpg' },
  { id: 'huaqingchi', name: '华清宫', sub: '临潼 · 温泉行宫', simple: true,
    note: '骊山脚下的唐代温泉行宫，唐玄宗与杨贵妃的故事发生地，有温泉汤池遗址和《长恨歌》夜间演出，与兵马俑同在临潼一线。沙盘放在东边缘示意位，非真实比例。',
    photo:'photos/huaqingchi.jpg' },
];

/* ============================ 1. 配色（日 / 夜） ============================ */
const C = {
  paper:     { day: 0xf4efe4, night: 0x101824 },
  plateTop:  { day: 0xc3d6a4, night: 0x1a2a2a },
  plateSide: { day: 0xa9926f, night: 0x131a22 },
  soil:      { day: 0x9c8460, night: 0x161e27 },
  grassLight:{ day: 0xcfe0a9, night: 0x203432 },
  plateRim:  { day: 0xc8ad79, night: 0x7a6538 },
  road:      { day: 0xe9e2d2, night: 0x2c394d },
  stone:     { day: 0xc4b79c, night: 0x768091 },
  stone2:    { day: 0xb1a489, night: 0x667182 },
  plaza:     { day: 0xf3eee2, night: 0x4a5870 },
  red:       { day: 0xa8332a, night: 0xa83e32 },
  redDark:   { day: 0x8e2f22, night: 0x8e352c },
  tileGreen: { day: 0x2f7d54, night: 0x2f8058 },
  tileGrey:  { day: 0x8e96a1, night: 0x5d697c },
  tileRed:   { day: 0xb8584a, night: 0x8c4c42 },
  gold:      { day: 0xd9a642, night: 0xc29b44 },
  white:     { day: 0xf1ece0, night: 0x8e9bad },
  wood:      { day: 0x9c6b45, night: 0x5c4231 },
  glass:     { day: 0xb9cdd8, night: 0x3a5a7d },
  glowWarm:  { day: 0xf0c98d, night: 0xffc37a },
  glowCyan:  { day: 0x8fb9d6, night: 0x7fd4ff },
  signDark:  { day: 0x2f3a44, night: 0x1d2630 },
  grass:     { day: 0xb7d39d, night: 0x253c38 },
  grassDeep: { day: 0xa3c488, night: 0x1f342f },
  water:     { day: 0x62b6df, night: 0x2d8cc9 },
  hillFar:   { day: 0xa6cb98, night: 0x243646 },
  hillNear:  { day: 0x8abd7f, night: 0x2b424d },
  blockPad:  { day: 0xd7dfbf, night: 0x222d3e },
  campusLawn:{ day: 0xbad5a2, night: 0x263e38 },
  track:     { day: 0xd66e52, night: 0x6e3a33 },
  strip:     { day: 0xf5d38a, night: 0xffc96e },
  lantern:   { day: 0xd8412f, night: 0xff5a3c },
};

const registry = [];

function makeMat(pair, opt = {}) {
  const { glow = 0, emissiveColor = 0xffc37a, rough = 0.92, metal = 0.03 } = opt;
  const m = new THREE.MeshStandardMaterial({ color: pair.day, roughness: rough, metalness: metal });
  registry.push({
    m, day: pair.day, night: pair.night,
    nightEm: glow > 0 ? emissiveColor : null,
    nightEi: glow,
  });
  return m;
}

/* ============================ 2. 兼容层（治屋顶乱飞） ============================ */
function bakeTransforms(root) {
  root.traverse((o) => {
    if (!o.isMesh) return;
    const s = o.scale, r = o.rotation;
    if (s.x !== 1 || s.y !== 1 || s.z !== 1) {
      o.geometry.scale(s.x, s.y, s.z);
      o.scale.set(1, 1, 1);
    }
    if (r.x || r.y || r.z) {
      const e = new THREE.Euler(r.x, r.y, r.z, r.order);
      o.geometry.applyMatrix4(new THREE.Matrix4().makeRotationFromEuler(e));
      o.rotation.set(0, 0, 0);
    }
  });
}

function bakeScale(root, sx, sy, sz) {
  root.traverse((o) => {
    if (!o.isMesh) return;
    o.geometry.scale(sx, sy, sz);
    o.position.set(o.position.x * sx, o.position.y * sy, o.position.z * sz);
  });
}

const LEGACY_COLOR = {
  0x5a5f6e: C.stone.day, 0x3f4452: C.stone2.day, 0x8e2f22: C.red.day,
  0x1f7a4d: C.tileGreen.day, 0xe8b458: C.gold.day, 0xffd88a: C.glowWarm.day,
  0xe8e2d4: C.white.day, 0x4a5060: C.tileGrey.day, 0x8b8f9c: C.stone2.day,
  0xc7a16b: 0xe0c9a6, 0x8a6a45: C.stone2.day, 0x5c4630: C.tileGrey.day,
  0xd8cbb0: C.white.day, 0x9e2f22: C.tileRed.day, 0x6b7280: C.stone2.day,
  0xff3b30: 0xd8412f, 0x2a1416: 0xd9cfb8, 0x2b4a6b: C.glass.day,
  0x4cc9f0: C.glowCyan.day, 0x111827: C.signDark.day, 0x9fb3c8: C.stone2.day,
};
const LEGACY_NIGHT = {
  0xded7c6: C.stone.night, 0xcdc5b2: C.stone2.night, 0xa8332a: C.red.night,
  0x2f7d54: C.tileGreen.night, 0xd9a642: C.gold.night, 0xf0c98d: C.glowWarm.night,
  0xf1ece0: C.white.night, 0x8e96a1: C.tileGrey.night, 0xb8584a: C.tileRed.night,
  0xd8412f: 0xd8412f, 0xd9cfb8: 0x4f5866, 0xb9cdd8: C.glass.night,
  0x8fb9d6: C.glowCyan.night, 0x2f3a44: C.signDark.night, 0xe0c9a6: 0x6b5b46,
};

function repaintLegacy(root) {
  const lanterns = [];
  root.traverse((o) => {
    if (!o.isMesh || !o.material) return;
    const old = o.material.color ? o.material.color.getHex() : 0x999999;
    const dayHex = LEGACY_COLOR[old] !== undefined ? LEGACY_COLOR[old] : old;
    const nightHex = LEGACY_NIGHT[dayHex] !== undefined ? LEGACY_NIGHT[dayHex] : dayHex;
    const isGlow = old === 0xffd88a || old === 0xff3b30 || old === 0x4cc9f0;
    const m = new THREE.MeshStandardMaterial({
      color: dayHex, roughness: isGlow ? 0.7 : 0.92, metalness: 0.03,
    });
    o.material = m;
    o.castShadow = true;
    o.receiveShadow = true;
    registry.push({
      m, day: dayHex, night: nightHex,
      nightEm: isGlow ? (old === 0x4cc9f0 ? 0x7fd4ff : 0xffc37a) : null,
      nightEi: isGlow ? 1.1 : 0,
    });
    if (old === 0xff3b30) lanterns.push(o);
  });
  return lanterns;
}

function adoptModel(g, wMeters, hMeters, opt = {}) {
  const lanterns = opt.keepColor ? [] : repaintLegacy(g);
  bakeTransforms(g);

  // 修屋顶比例（关键）：build.js 的屋顶底面偏宽、坡度只有 22° 左右，
  // 再横向放大就会像一块绿板子盖住屋身。这里把锥形屋顶按"底边不动、收窄、拔高"重塑，
  // 让檐口坡度接近 38°，上下两层之间的红墙露出来，同时不做非等比旋转（不会斜切）。
  g.traverse((o) => {
    if (!o.isMesh || o.geometry.type !== 'ConeGeometry') return;
    const geo = o.geometry;
    geo.computeBoundingBox();
    const bb = geo.boundingBox;
    const minY = bb.min.y;
    geo.translate(0, -minY, 0);   // 底边移到局部 y=0
    geo.scale(0.82, 1.4, 0.82);   // 温和收窄挑檐、加陡屋面到约 33°
    geo.translate(0, minY, 0);    // 底边放回原来的高度
    geo.computeVertexNormals();
  });

  const bb = new THREE.Box3().setFromObject(g);
  const size = bb.getSize(new THREE.Vector3());
  const sx = (wMeters / U) / Math.max(size.x, 0.001);
  const sy = (hMeters * (opt.hExag !== undefined ? opt.hExag : EXAG) / U) / Math.max(size.y, 0.001);
  const sz = (opt.dMeters !== undefined ? opt.dMeters / U : wMeters / U) / Math.max(size.z, 0.001);
  bakeScale(g, sx, sy, sz);
  const bb2 = new THREE.Box3().setFromObject(g);
  const c = bb2.getCenter(new THREE.Vector3());
  g.position.set(-c.x, -bb2.min.y, -c.z);
  const wrap = new THREE.Group();
  wrap.add(g);
  wrap.userData.lanterns = lanterns;
  return wrap;
}

/* ==================== 3. 建筑模型：全部在 build.js ====================
 * 地标模型（钟楼 / 陕博 / 大雁塔 / 大唐不夜城 / 万象城 / 鼓楼 / 书院门 / 广仁寺 /
 * 小雁塔 / 城隍庙 / 清真大寺 / 电视塔 / 西北大学）都由 build.js 的 builder 生成，
 * 通过 adoptModel / placeModel 摆进场景。builder 统一签名：
 *   自造材质型：buildXxx()                  → 内部 mat()，靠 adoptModel 接管昼夜色
 *   注入材质型：buildXxx(makeMat, C)        → 材质进 registry，昼夜自动换色
 * ====================================================================== */
/* ============================ 4. 工具函数 ============================ */
function mulberry32(a) {
  return function () {
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

let blobTex = null;
function getBlobTexture() {
  if (blobTex) return blobTex;
  const cv = document.createElement('canvas');
  cv.width = cv.height = 128;
  const ctx = cv.getContext('2d');
  const g = ctx.createRadialGradient(64, 64, 3, 64, 64, 62);
  g.addColorStop(0, 'rgba(38,32,22,0.32)');
  g.addColorStop(0.5, 'rgba(38,32,22,0.14)');
  g.addColorStop(1, 'rgba(38,32,22,0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 128, 128);
  blobTex = new THREE.CanvasTexture(cv);
  return blobTex;
}

function makeFrameGeo() {
  const s = new THREE.Shape();
  s.moveTo(-0.5, -0.5); s.lineTo(0.5, -0.5); s.lineTo(0.5, 0.5); s.lineTo(-0.5, 0.5); s.closePath();
  const h = new THREE.Path();
  h.moveTo(-0.465, -0.465); h.lineTo(-0.465, 0.465); h.lineTo(0.465, 0.465); h.lineTo(0.465, -0.465); h.closePath();
  s.holes.push(h);
  const geo = new THREE.ExtrudeGeometry(s, { depth: 1, bevelEnabled: false });
  geo.rotateX(-Math.PI / 2);
  return geo;
}

// 圆角底板：街区/绿地不再是尖角方片，四角倒圆，整城少一半"直角味"
function makeRoundedSlabGeo(r = 0.13, h = 0.05) {
  const s = new THREE.Shape();
  const b = 0.5, k = Math.min(r, 0.48);
  s.moveTo(-b + k, -b);
  s.lineTo(b - k, -b);
  s.quadraticCurveTo(b, -b, b, -b + k);
  s.lineTo(b, b - k);
  s.quadraticCurveTo(b, b, b - k, b);
  s.lineTo(-b + k, b);
  s.quadraticCurveTo(-b, b, -b, b - k);
  s.lineTo(-b, -b + k);
  s.quadraticCurveTo(-b, -b, -b + k, -b);
  const geo = new THREE.ExtrudeGeometry(s, { depth: h, bevelEnabled: false, curveSegments: 4 });
  geo.rotateX(-Math.PI / 2);
  geo.computeVertexNormals();
  return geo;
}

function addEdgeStrips(root, mat) {
  const targets = [];
  root.traverse((o) => {
    if (!o.isMesh || o.userData.isEdge) return;
    if (o.geometry.type === 'SphereGeometry' || o.geometry.type === 'CircleGeometry') return;
    targets.push(o);
  });
  const tmpBox = new THREE.Box3();
  const sz = new THREE.Vector3();
  targets.forEach((o) => {
    if (!o.geometry.attributes.position) return;
    tmpBox.setFromBufferAttribute(o.geometry.attributes.position);
    tmpBox.getSize(sz);
    if (Math.max(sz.x, sz.z) < 0.35 || sz.y < 0.05) return;
    const eg = new THREE.EdgesGeometry(o.geometry, 34);
    const ls = new THREE.LineSegments(eg, mat);
    ls.scale.setScalar(1.006);   // 稍微浮出表面一点，防止共面闪线变虚线
    ls.userData.isEdge = true;
    o.add(ls);
  });
}

function addGroundHalo(group, cx, cz, w, d, y, mat) {
  const t = 0.13, h = 0.08;
  [
    [w + t, t, cx, cz - d / 2], [w + t, t, cx, cz + d / 2],
    [t, d + t, cx - w / 2, cz], [t, d + t, cx + w / 2, cz],
  ].forEach(([bw, bd, px, pz]) => {
    const m = new THREE.Mesh(new THREE.BoxGeometry(bw, h, bd), mat);
    m.position.set(px, y, pz);
    group.add(m);
  });
}

function flatEllipse(cx, cz, rx, rz, mat, y, wobble = 0, seed = 1) {
  const shape = new THREE.Shape();
  const N = 48;
  const rnd = mulberry32(seed);
  const phase = rnd() * 6.28;
  for (let i = 0; i <= N; i++) {
    const a = (i / N) * Math.PI * 2;
    const k = 1 + wobble * (Math.sin(a * 3 + phase) * 0.6 + Math.cos(a * 5 + phase) * 0.4);
    const px = cx + Math.cos(a) * rx * k;
    const pz = cz + Math.sin(a) * rz * k;
    if (i === 0) shape.moveTo(px, -pz); else shape.lineTo(px, -pz);
  }
  const geo = new THREE.ShapeGeometry(shape);
  geo.rotateX(-Math.PI / 2);
  const mesh = new THREE.Mesh(geo, mat);
  mesh.position.y = y;
  mesh.receiveShadow = true;
  return mesh;
}

// 低频"片区"噪声：让绿地、楼高成片起伏，而不是一格一格随机跳（否则整座城像棋盘格）
function blobHash(a, b) {
  const s = Math.sin(a * 127.1 + b * 311.7) * 43758.5453;
  return s - Math.floor(s);
}
function blobNoise(u, v) {
  const iu = Math.floor(u), iv = Math.floor(v);
  const fu = u - iu, fv = v - iv;
  const sx = fu * fu * (3 - 2 * fu), sy = fv * fv * (3 - 2 * fv);
  const a = blobHash(iu, iv), b = blobHash(iu + 1, iv);
  const c = blobHash(iu, iv + 1), d = blobHash(iu + 1, iv + 1);
  return (a * (1 - sx) + b * sx) * (1 - sy) + (c * (1 - sx) + d * sx) * sy;
}

const METRO_LINES = [  {
    id: 'L1', name: '1号线', color: 0x2b7de9,
    stops: [
      ['玉祥门', 34.2668, 108.9145], ['洒金桥', 34.2665, 108.9285],
      ['北大街', 34.2658, 108.9450, true], ['五路口', 34.2660, 108.9580, true],
      ['朝阳门', 34.2655, 108.9680], ['康复路', 34.2653, 108.9770], ['通化门', 34.2650, 108.9860],
    ],
  },
  {
    id: 'L2', name: '2号线', color: 0xe23b3b,
    stops: [
      ['安远门', 34.2785, 108.9452], ['北大街', 34.2658, 108.9450, true],
      ['钟楼', 34.2611, 108.9450, true], ['永宁门', 34.2498, 108.9450],
      ['南稍门', 34.2415, 108.9450], ['体育场', 34.2340, 108.9450],
      ['小寨', 34.2255, 108.9450, true], ['纬一街', 34.2165, 108.9455],
      ['电视塔', 34.1995, 108.9485],
    ],
  },
  {
    id: 'L3', name: '3号线', color: 0x8b5cf6,
    stops: [
      ['太白南路', 34.2295, 108.9195], ['吉祥村', 34.2280, 108.9315],
      ['小寨', 34.2255, 108.9450, true], ['大雁塔', 34.2246, 108.9575, true],
      ['北池头', 34.2290, 108.9655], ['青龙寺', 34.2410, 108.9775], ['延兴门', 34.2470, 108.9885],
    ],
  },
  {
    id: 'L4', name: '4号线', color: 0x16b8a6,
    stops: [
      ['五路口', 34.2660, 108.9580, true], ['大差市', 34.2555, 108.9580],
      ['李家村', 34.2445, 108.9598], ['科技大学', 34.2335, 108.9602],
      ['大雁塔', 34.2246, 108.9575, true], ['大唐芙蓉园', 34.2155, 108.9645],
      ['曲江池西', 34.2050, 108.9625], ['航天大道', 34.1885, 108.9625],
    ],
  },
  {
    id: 'L5', name: '5号线', color: 0xf0a31e,
    stops: [
      ['西北工业大学', 34.2404, 108.9132], ['边家村', 34.2409, 108.9210],
      ['黄雁村', 34.2406, 108.9292], ['南稍门', 34.2415, 108.9450, true],
      ['文艺路', 34.2404, 108.9538], ['太乙路', 34.2398, 108.9632],
      ['青龙寺', 34.2410, 108.9775, true], ['雁翔路', 34.2385, 108.9880],
    ],
  },
  {
    id: 'L6', name: '6号线', color: 0xef7f2c,
    stops: [
      ['丰庆路', 34.2500, 108.9085], ['西门外', 34.2565, 108.9155],
      ['广济街', 34.2610, 108.9305], ['钟楼', 34.2611, 108.9450, true],
      ['大差市', 34.2555, 108.9580, true], ['和平门', 34.2520, 108.9705],
      ['万寿路', 34.2470, 108.9800], ['纺织城', 34.2520, 108.9960],
    ],
  },
  {
    id: 'L8', name: '8号线', color: 0x6b53c9,
    stops: [
      ['安远门', 34.2785, 108.9452, true], ['朝阳门', 34.2655, 108.9688],
      ['长乐门', 34.2585, 108.9688], ['和平门', 34.2518, 108.9688],
      ['永宁门', 34.2498, 108.9450, true], ['朱雀门', 34.2552, 108.9325],
      ['西门', 34.2614, 108.9148], ['尚武门', 34.2725, 108.9285],
      ['安远门', 34.2785, 108.9452, true],
    ],
  },
];

/* ============================ 5. 主体 ============================ */
export async function createCity({ canvas, labelsBox = null, onStatus = () => {} }) {
  const W = () => innerWidth, H = () => innerHeight;
  const rnd = mulberry32(20261223);
  const rr = (a, b) => a + rnd() * (b - a);

  const rad = (d) => (d * Math.PI) / 180;
  const midLat = (BOUNDS.north + BOUNDS.south) / 2;
  const W_MET = (BOUNDS.east - BOUNDS.west) * 111320 * Math.cos(rad(midLat));
  const D_MET = (BOUNDS.north - BOUNDS.south) * 111320;
  const PW = W_MET / U;
  const PD = D_MET / U;

  const project = (lat, lon) => [
    ((lon - BOUNDS.west) / (BOUNDS.east - BOUNDS.west) - 0.5) * PW,
    ((BOUNDS.north - lat) / (BOUNDS.north - BOUNDS.south) - 0.5) * PD,
  ];

  onStatus('正在搭建沙盘底座与街区…');

  /* ---------- 渲染器与场景 ---------- */
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 1.5));
  renderer.setSize(W(), H());
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.0;

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(C.paper.day);
  scene.fog = new THREE.Fog(C.paper.day, 600, 1500);

  /* ---------- 真实天空：渐变穹顶 + 日月光晕 + 飘动云层 + 星空 ---------- */
  const skyUni = {
    uZenith: { value: new THREE.Color(0x2f6cb4) },
    uHorizon: { value: new THREE.Color(0xdfeaf0) },
    uGround: { value: new THREE.Color(0xcfc8b8) },
    uSunDir: { value: new THREE.Vector3(0.45, 0.62, 0.64).normalize() },
    uSunColor: { value: new THREE.Color(0xfff3d8) },
    uSunAmt: { value: 1.0 },
    uNight: { value: 0.0 },
    uCloud: { value: 0.2 },
    uCloudCol: { value: new THREE.Color(0xffffff) },
    uCloudDark: { value: new THREE.Color(0x87909a) },
    uHaze: { value: 0.05 },
    uHazeCol: { value: new THREE.Color(0xd8d2c2) },
    uStars: { value: 0.0 },
    uFlash: { value: 0.0 },
    uTime: { value: 0.0 },
  };
  const skyMat = new THREE.ShaderMaterial({
    uniforms: skyUni,
    side: THREE.BackSide,
    depthWrite: false,
    fog: false,
    vertexShader: `
      varying vec3 vDir;
      void main() {
        vDir = position;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: `
      precision highp float;
      varying vec3 vDir;
      uniform vec3 uZenith, uHorizon, uGround, uSunDir, uSunColor, uCloudCol, uCloudDark, uHazeCol;
      uniform float uSunAmt, uNight, uCloud, uHaze, uStars, uFlash, uTime;

      float hash21(vec2 p) {
        p = fract(p * vec2(123.34, 456.21));
        p += dot(p, p + 45.32);
        return fract(p.x * p.y);
      }
      float vnoise(vec2 p) {
        vec2 i = floor(p); vec2 f = fract(p);
        vec2 u = f * f * (3.0 - 2.0 * f);
        float a = hash21(i);
        float b = hash21(i + vec2(1.0, 0.0));
        float c = hash21(i + vec2(0.0, 1.0));
        float d = hash21(i + vec2(1.0, 1.0));
        return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
      }
      float fbm(vec2 p) {
        float s = 0.0; float a = 0.5;
        for (int i = 0; i < 5; i++) { s += a * vnoise(p); p *= 2.07; a *= 0.5; }
        return s;
      }
      void main() {
        vec3 d = normalize(vDir);
        float h = clamp(d.y, -1.0, 1.0);
        float up = clamp(h, 0.0, 1.0);
        vec3 col = mix(uHorizon, uZenith, pow(up, 0.62));
        if (h < 0.0) col = mix(uHorizon, uGround, clamp(-h * 2.6, 0.0, 1.0));
        float sd = max(dot(d, normalize(uSunDir)), 0.0);
        float disk = smoothstep(0.99950, 0.99985, sd);
        float glow = pow(sd, 170.0) * 0.65 + pow(sd, 9.0) * 0.10;
        col += uSunColor * (disk * 2.3 + glow) * uSunAmt;
        if (h > -0.03) {
          vec2 sp = d.xz / max(d.y + 0.15, 0.045);
          vec2 q = sp * 0.85 + vec2(uTime * 0.010, uTime * 0.0042);
          float n = fbm(q) * 0.78 + fbm(q * 2.6 + 11.3) * 0.34;
          float cov = clamp(uCloud, 0.0, 1.0);
          float th = mix(0.92, 0.16, cov);
          float c = smoothstep(th, th + 0.26, n);
          c *= smoothstep(-0.03, 0.14, h);
          float dark = clamp(cov * 0.92 - (n - 0.55) * 0.5, 0.0, 1.0);
          vec3 cc = mix(uCloudCol, uCloudDark, dark);
          col = mix(col, cc, clamp(c * (0.32 + cov * 0.9), 0.0, 0.96));
        }
        if (uStars > 0.01) {
          vec2 g = floor(d.xz / max(abs(d.y) + 0.06, 0.06) * 230.0);
          float st = step(0.9965, hash21(g)) * smoothstep(0.0, 0.4, h);
          col += vec3(0.90, 0.94, 1.0) * st * uStars;
        }
        float hz = pow(1.0 - up, 2.4) * uHaze;
        col = mix(col, uHazeCol, clamp(hz * 1.5, 0.0, 0.9));
        col += vec3(0.72, 0.78, 0.95) * uFlash;
        gl_FragColor = vec4(col, 1.0);
      }
    `,
  });
  const skyDome = new THREE.Mesh(new THREE.SphereGeometry(2600, 40, 24), skyMat);
  skyDome.frustumCulled = false;
  skyDome.renderOrder = -10;
  scene.add(skyDome);

  const camera = new THREE.PerspectiveCamera(34, W() / H(), 0.5, 4000);
  const controls = new OrbitControls(camera, canvas);
  controls.enableDamping = true;
  controls.dampingFactor = 0.07;
  controls.enablePan = true;
  controls.screenSpacePanning = false;
  controls.minDistance = 15;
  controls.maxDistance = Math.max(PW, PD) * 2.3;
  controls.minPolarAngle = 0.18;
  controls.maxPolarAngle = Math.PI * 0.43;
  controls.autoRotate = false;
  // 用户一旦自己拖动/缩放过镜头，就不再让"窗口尺寸变化"自动归位，避免打断浏览
  let userMoved = false;
  controls.addEventListener('start', () => { userMoved = true; });

  const [htx, htz] = project(34.2305, 108.9425);
  // 目标点略向西、略向南微调，让整块底板在"左侧列表栏右侧"的可用屏幕区域里居中，底部完整露出秦岭
  const HOME_TGT = new THREE.Vector3(htx - 14, 0, htz + 12);
  /* 默认机位距离随窗口宽高比自适应：
     宽屏（≈1.62）保持 342 的原有观感；窗口变窄（如半屏、竖窗口）时按比例自动拉远，
     让整块底板、护城河和南侧秦岭山始终完整落在画面里，不被裁掉。 */
  const HOME_BASE = 342, ASPECT_REF = 1.62;
  let HOME_POS = new THREE.Vector3();
  function updateHomeDist() {
    const a = Math.max(camera.aspect || ASPECT_REF, 0.3);
    const k = Math.min(Math.max(ASPECT_REF / a, 1), 2.6);
    HOME_POS = HOME_TGT.clone().add(
      new THREE.Vector3(0.07, 1.10, 1.0).normalize().multiplyScalar(HOME_BASE * k),
    );
  }
  updateHomeDist();
  camera.position.copy(HOME_POS);
  controls.target.copy(HOME_TGT);

  /* ---------- 灯光（加大明暗对比，让阴影把体块托出来） ---------- */
  const hemi = new THREE.HemisphereLight(0xfffdf8, 0xcfc3a8, 0.56);
  scene.add(hemi);
  const sun = new THREE.DirectionalLight(0xfff1d6, 1.85);
  // 太阳放在镜头前侧方（南偏西）：楼体南面、屋顶和秦岭朝南的坡面都被照亮，体块层次最立体
  sun.position.set(-PW * 0.62, 230, PD * 0.30);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  const sc = sun.shadow.camera;
  const half = Math.max(PW, PD) * 0.72;
  sc.left = -half; sc.right = half; sc.top = half; sc.bottom = -half;
  sc.near = 10; sc.far = 1100;
  sun.shadow.bias = -0.0005;
  sun.shadow.normalBias = 0.06;
  scene.add(sun);
  const amb = new THREE.AmbientLight(0xffffff, 0.16);
  scene.add(amb);

  /* ---------- 底座（无地图贴图） ---------- */
  const world = new THREE.Group();
  scene.add(world);

  const plateTopMat = makeMat(C.plateTop, { rough: 0.96 });
  const plateSideMat = makeMat(C.plateSide, { rough: 0.9 });
  const thick = 8;
  const body = new THREE.Mesh(
    new THREE.BoxGeometry(PW, thick, PD),
    [plateSideMat, plateSideMat, plateTopMat, plateSideMat, plateSideMat, plateSideMat],
  );
  body.position.y = -thick / 2;
  body.receiveShadow = true;
  world.add(body);

  const deskMat = new THREE.MeshStandardMaterial({ color: 0xf4efe4, roughness: 1 });
  const desk = new THREE.Mesh(new THREE.PlaneGeometry(4000, 4000), deskMat);
  desk.rotation.x = -Math.PI / 2;
  desk.position.y = -thick - 0.05;
  desk.receiveShadow = true;
  scene.add(desk);

  const rimMat = makeMat(C.plateRim, { rough: 0.45, metal: 0.35, glow: 0.35 });
  [-0.35, -thick + 0.5].forEach((ry) => {
    const bw = 0.28;
    [
      [PW + bw, bw, 0, -PD / 2], [PW + bw, bw, 0, PD / 2],
      [bw, PD + bw, -PW / 2, 0], [bw, PD + bw, PW / 2, 0],
    ].forEach(([w, d, x, z]) => {
      const m = new THREE.Mesh(new THREE.BoxGeometry(w, 0.32, d), rimMat);
      m.position.set(x, ry, z);
      world.add(m);
    });
  });

  /* ---------- 地形：城圈里是平的，一出城就抬起来（南边接秦岭坡地） ---------- */
  // 城圈净空：路网、街区、树都在这个矩形里，保证建筑不会踩到斜坡上
  const coreX = PW / 2 - 14;
  const coreZS = PD / 2 - 21;
  const coreZN = -PD / 2 + 14;
  const smooth01 = (t) => { const u = Math.min(1, Math.max(0, t)); return u * u * (3 - 2 * u); };

  // 城圈外几座固定的小山包：让边缘不是一刀切的坡，而是起伏的丘
  const HILLS = [
    [-PW / 2 + 7, -PD / 2 + 14, 11, 5.2], [PW / 2 - 8, -PD / 2 + 20, 12, 4.2],
    [-PW / 2 + 8, -14, 10, 3.4], [PW / 2 - 7, -30, 9, 3.0],
    [-PW / 2 + 9, 34, 11, 3.6], [PW / 2 - 9, 30, 10, 3.2],
    [-34, coreZS + 9, 15, 4.2], [36, coreZS + 8, 16, 3.6],
    [-2, coreZS + 12, 18, 5.0], [-PW / 2 + 6, -PD / 2 + 30, 8, 2.6],
    [PW / 2 - 5, -PD / 2 + 34, 8, 2.4],
  ];

  function terrainH(x, z) {
    const dx = Math.max(Math.abs(x) - coreX, 0);
    const dzS = Math.max(z - coreZS, 0);
    const dzN = Math.max(coreZN - z, 0);
    const dz = Math.max(dzS, dzN);
    const d = Math.hypot(dx, dz);
    if (d < 0.001) return 0;
    const s = smooth01(d / 10);
    // 两个八度的缓起伏：边坡不是一刀切的直线
    const n = Math.sin(x * 0.083 + 1.7) * Math.cos(z * 0.071 - 0.6)
            + Math.sin(x * 0.19 - 0.9) * Math.cos(z * 0.163 + 1.2) * 0.45;
    let h = s * (1.4 + n * 0.9);
    // 边缘的几座圆丘
    for (const [hx, hz, hr, hh] of HILLS) {
      const dd = ((x - hx) ** 2 + (z - hz) ** 2) / (2 * hr * hr);
      if (dd < 4) h += hh * Math.exp(-dd) * smooth01(d / 3.5);
    }
    // 南侧朝秦岭山脚一路抬升，城与山之间不再是空地
    const south = smooth01(dzS / 14);
    h += south * south * 5.4;
    return Math.max(0, h);
  }
  const groundY = (x, z) => 0.012 + terrainH(x, z);

  {
    const seg = 200;
    const terrGeo = new THREE.PlaneGeometry(PW + 0.5, PD + 0.5, seg, seg);
    terrGeo.rotateX(-Math.PI / 2);
    const pos = terrGeo.attributes.position;
    const col = new Float32Array(pos.count * 3);
    const cLow = new THREE.Color(0xc9dda8), cMid = new THREE.Color(0x9fc07c);
    const cHigh = new THREE.Color(0x7fa868), cSoil = new THREE.Color(0xb0aa8e);
    const tmpC = new THREE.Color();
    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i), z = pos.getZ(i);
      const h = terrainH(x, z);
      pos.setY(i, 0.012 + h);
      tmpC.copy(cLow).lerp(cMid, smooth01(h / 2.6));
      if (h > 1.8) tmpC.lerp(cHigh, smooth01((h - 1.8) / 2.8) * 0.85);
      const slope = Math.abs(terrainH(x + 1.5, z) - h) + Math.abs(terrainH(x, z + 1.5) - h);
      tmpC.lerp(cSoil, smooth01(slope / 2.6) * 0.5);
      const j = 0.94 + blobHash(x * 0.7, z * 0.7) * 0.12;
      col[i * 3] = tmpC.r * j; col[i * 3 + 1] = tmpC.g * j; col[i * 3 + 2] = tmpC.b * j;
    }
    terrGeo.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
    terrGeo.computeVertexNormals();
    const terrMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 1, metalness: 0 });
    const terrain = new THREE.Mesh(terrGeo, terrMat);
    terrain.receiveShadow = true;
    world.add(terrain);
  }

  /* ---------- 通用材质 ---------- */
  const grassMat = makeMat(C.grass, { rough: 1 });
  const grassDeepMat = makeMat(C.grassDeep, { rough: 1 });
  const waterMat = makeMat(C.water, { rough: 0.22, metal: 0.12, glow: 0.9, emissiveColor: 0x36b6ff });
  const roadMat = makeMat(C.road, { rough: 0.95 });
  const plazaMat = makeMat(C.plaza, { rough: 0.95 });
  const stripMat = makeMat(C.strip, { glow: 2.2, emissiveColor: 0xffc76b, rough: 0.6 });
  const lanternMat = makeMat(C.lantern, { glow: 1.5, emissiveColor: 0xff5a3c });
  const edgeLineMat = new THREE.LineBasicMaterial({ color: 0xffd27d, transparent: true, opacity: 0.45 });

  /* ---------- 城墙几何中心与尺寸 ---------- */
  const [wx0, wz1] = project(WALL.south, WALL.west);
  const [wx1, wz0] = project(WALL.north, WALL.east);
  const wcx = (wx0 + wx1) / 2, wcz = (wz0 + wz1) / 2;
  const whw = (wx1 - wx0) / 2, whd = (wz1 - wz0) / 2;

  function wallOffsetM(x, z) {
    const dx = Math.max(Math.abs(x - wcx) - whw, 0);
    const dz = Math.max(Math.abs(z - wcz) - whd, 0);
    const outsideU = Math.hypot(dx, dz);
    const insideU = -Math.min(whw - Math.abs(x - wcx), whd - Math.abs(z - wcz));
    return (outsideU > 0 ? outsideU : insideU) * U;
  }

  /* ---------- 点位净空区 ---------- */
  const CLEAR_M = [
    ['zhonglou', 250], ['gulou', 175], ['shuyuanmen', 150], ['guangrensi', 180],
    ['xiaoyanta', 230], ['chenghuang', 145], ['qingzhensi', 150],
    ['shxbm', 240], ['dayanta', 330], ['bhc', 260], ['mixc', 330], ['tv', 110],
  ].map(([id, r]) => {
    const [x, z] = project(GEO[id][0], GEO[id][1]);
    return { id, x, z, r };
  });

  const [nwuX, nwuZ] = project(GEO.nwu[0], GEO.nwu[1]);
  function inCampus(x, z, pad = 0) {
    return Math.abs(x - nwuX) < 13.5 + pad && Math.abs(z - nwuZ) < 10.5 + pad;
  }

  /* ---------- 公园与湖泊 ---------- */
  const PARKS = [
    { name: '兴庆宫', lat: 34.2512, lon: 108.9685, rx: 260, rz: 310, lake: [34.2520, 108.9695, 125, 88] },
    { name: '曲江池', lat: 34.1995, lon: 108.9685, rx: 330, rz: 280, lake: [34.2000, 108.9685, 215, 125] },
    { name: '芙蓉园', lat: 34.2150, lon: 108.9700, rx: 270, rz: 235, lake: [34.2155, 108.9705, 105, 78] },
    { name: '大慈恩寺', lat: 34.2246, lon: 108.9592, rx: 290, rz: 270 },
    { name: '荐福寺', lat: 34.2436, lon: 108.9403, rx: 215, rz: 205 },
    { name: '莲湖公园', lat: 34.2655, lon: 108.9320, rx: 170, rz: 145, lake: [34.2655, 108.9322, 85, 52] },
    { name: '革命公园', lat: 34.2715, lon: 108.9610, rx: 200, rz: 165 },
    { name: '电视塔公园', lat: 34.2040, lon: 108.9460, rx: 180, rz: 160 },
  ].map((p, idx) => {
    const [x, z] = project(p.lat, p.lon);
    let lakeObj = null;
    if (p.lake) {
      const [lx, lz] = project(p.lake[0], p.lake[1]);
      lakeObj = { x: lx, z: lz, rx: p.lake[2] / U, rz: p.lake[3] / U };
    }
    return { ...p, x, z, rxU: p.rx / U, rzU: p.rz / U, lakeObj, idx };
  });

  function inPark(x, z, scale = 1.0) {
    for (const p of PARKS) {
      const e = ((x - p.x) / (p.rxU * scale)) ** 2 + ((z - p.z) / (p.rzU * scale)) ** 2;
      if (e < 1) return true;
    }
    return false;
  }

  /* ---------- 地铁线段（用于建筑让位） ---------- */
  const metroSegs = [];
  const metroDefs = METRO_LINES.map((ln) => {
    const all = ln.stops.map(([nm, la, lo, inter]) => {
      const [x, z] = project(la, lo);
      return { name: nm, x, z, inter: !!inter };
    });
    // 只保留落在平台范围内的站点，免得线路冲出城圈悬在坡地上
    const inside = (p) => Math.abs(p.x) < coreX - 0.8 && p.z > coreZN + 0.8 && p.z < coreZS + 0.8;
    let pts = all.filter(inside);
    if (pts.length < 2) pts = all.slice(0, 2);
    for (let i = 0; i < pts.length - 1; i++) {
      metroSegs.push([pts[i].x, pts[i].z, pts[i + 1].x, pts[i + 1].z]);
    }
    return { ...ln, pts };
  });

  function distToSeg(x, z, s) {
    const [x1, z1, x2, z2] = s;
    const vx = x2 - x1, vz = z2 - z1;
    const l2 = vx * vx + vz * vz || 1e-6;
    let t = ((x - x1) * vx + (z - z1) * vz) / l2;
    t = Math.max(0, Math.min(1, t));
    return Math.hypot(x - (x1 + t * vx), z - (z1 + t * vz));
  }
  function nearMetro(x, z, r) {
    for (const s of metroSegs) if (distToSeg(x, z, s) < r) return true;
    return false;
  }

  const [bhcAxisX] = project(0, 108.9594);
  function onBhcAxis(x, z) {
    const [, zTop] = project(34.2230, 0);
    const [, zBot] = project(34.2005, 0);
    return Math.abs(x - bhcAxisX) < 2.6 && z > zTop && z < zBot;
  }
  function nearClearLandmark(x, z, extraU = 0) {
    for (const c of CLEAR_M) {
      if (Math.hypot(x - c.x, z - c.z) * U < c.r + extraU) return true;
    }
    return false;
  }

  /* ---------- 道路网格（以钟楼为十字中心） ---------- */
  const [zx0, zz0] = project(GEO.zhonglou[0], GEO.zhonglou[1]);
  const pitch = 9.4;
  const roadW = 1.85;
  const wideRoadW = 2.7;

  const isMainX = (i) => (i === 0 || i === -3 || i === 1 || Math.abs(i) % 4 === 0);
  const isMainZ = (k) => (k === 0 || k === -2 || k === 2 || Math.abs(k) % 4 === 0);
  const xLines = [], zLines = [];

  const iMin = Math.floor((-PW / 2 - zx0) / pitch) - 1;
  const iMax = Math.ceil((PW / 2 - zx0) / pitch) + 1;
  for (let i = iMin; i <= iMax; i++) {
    const x = zx0 + i * pitch;
    if (Math.abs(x) < coreX - 0.4) xLines.push({ x, w: isMainX(i) ? wideRoadW : roadW, i });
  }
  const kMin = Math.floor((-PD / 2 - zz0) / pitch) - 1;
  const kMax = Math.ceil((PD / 2 - zz0) / pitch) + 1;
  for (let k = kMin; k <= kMax; k++) {
    const z = zz0 + k * pitch;
    if (z > coreZN + 0.4 && z < coreZS - 0.4) zLines.push({ z, w: isMainZ(k) ? wideRoadW : roadW, k });
  }

  // 街区大小要不一样才像城市：隔两条就废掉一条次要支路，拼出两倍大的"超级街区"。
  // 主路（宽路）一律保留，大动脉完整；这样方格网里就有 1×1、2×1、1×2、2×2 大小的街区混在一起。
  const xKeep = xLines.filter((l, idx) => l.w === wideRoadW || idx % 3 !== 1);
  const zKeep = zLines.filter((l, idx) => l.w === wideRoadW || idx % 3 !== 2);
  xLines.length = 0; xLines.push(...xKeep);
  zLines.length = 0; zLines.push(...zKeep);

  const roadGeo = new THREE.BoxGeometry(1, 1, 1);
  roadGeo.translate(0, 0.5, 0);
  const roadInst = new THREE.InstancedMesh(roadGeo, roadMat, xLines.length + zLines.length + 8);
  const m4 = new THREE.Matrix4();
  const qId = new THREE.Quaternion();
  const vPos = new THREE.Vector3();
  const vScl = new THREE.Vector3();
  let ri = 0;
  const roadMidZ = (coreZN + coreZS) / 2, roadLenZ = coreZS - coreZN;
  xLines.forEach(({ x, w }) => {
    vPos.set(x, 0.026, roadMidZ); vScl.set(w, 0.04, roadLenZ);
    m4.compose(vPos, qId, vScl); roadInst.setMatrixAt(ri++, m4);
  });
  zLines.forEach(({ z, w }) => {
    vPos.set(0, 0.026, z); vScl.set(coreX * 2, 0.04, w);
    m4.compose(vPos, qId, vScl); roadInst.setMatrixAt(ri++, m4);
  });
  roadInst.count = ri;
  roadInst.receiveShadow = true;
  world.add(roadInst);

  /* ---------- 路面细节：宽路中央黄虚线 + 两侧路缘石 ---------- */
  const dashMat = makeMat({ day: 0xf7e9b4, night: 0xf4d189 }, { rough: 0.75, glow: 0.3 });
  const curbMat = makeMat({ day: 0xeae4d6, night: 0x8e99a6 }, { rough: 0.9 });
  const dashList = [], curbList = [];
  xLines.forEach(({ x, w }) => {
    if (w !== wideRoadW) return;
    for (let z = coreZN + 1.6; z < coreZS - 1.4; z += 2.4) dashList.push([x, z, 1.15, 0.07, 0]);
    curbList.push([x - w / 2 + 0.05, roadMidZ, roadLenZ, 0.11, 0]);
    curbList.push([x + w / 2 - 0.05, roadMidZ, roadLenZ, 0.11, 0]);
  });
  zLines.forEach(({ z, w }) => {
    if (w !== wideRoadW) return;
    for (let x = -coreX + 1.6; x < coreX - 1.4; x += 2.4) dashList.push([x, z, 1.15, 0.07, 1]);
    curbList.push([0, z - w / 2 + 0.05, coreX * 2, 0.11, 1]);
    curbList.push([0, z + w / 2 - 0.05, coreX * 2, 0.11, 1]);
  });
  const flatGeo = new THREE.BoxGeometry(1, 1, 1);
  flatGeo.translate(0, 0.5, 0);
  const dashInst = new THREE.InstancedMesh(flatGeo, dashMat, Math.max(1, dashList.length));
  dashList.forEach(([x, z, l, w, hz], i) => {
    vPos.set(x, 0.066, z);
    vScl.set(hz ? l : w, 0.016, hz ? w : l);
    m4.compose(vPos, qId, vScl);
    dashInst.setMatrixAt(i, m4);
  });
  dashInst.count = dashList.length;
  dashInst.instanceMatrix.needsUpdate = true;
  world.add(dashInst);
  const curbInst = new THREE.InstancedMesh(flatGeo, curbMat, Math.max(1, curbList.length));
  curbList.forEach(([x, z, l, w, hz], i) => {
    vPos.set(x, 0.026, z);
    vScl.set(hz ? l : w, 0.056, hz ? w : l);
    m4.compose(vPos, qId, vScl);
    curbInst.setMatrixAt(i, m4);
  });
  curbInst.count = curbList.length;
  curbInst.instanceMatrix.needsUpdate = true;
  world.add(curbInst);

  /* ---------- 路口街心广场：圆形铺装，破一破满屏直角棋盘 ---------- */
  const isectList = [];
  xLines.forEach(({ x: lx }) => {
    zLines.forEach(({ z: lz }) => {
      if (Math.abs(lx) < 2.2 && Math.abs(lz) < 2.2) return;          // 钟楼十字留空
      if (blobHash(lx * 3.1 + 11.7, lz * 3.1 - 4.3) < 0.34) isectList.push([lx, lz]);
    });
  });
  if (isectList.length) {
    const knobGeo = new THREE.CircleGeometry(1, 20);
    knobGeo.rotateX(-Math.PI / 2);
    const knobMat = makeMat({ day: 0xffffff, night: 0x9198a1 }, { rough: 0.96 });
    const knobInst = new THREE.InstancedMesh(knobGeo, knobMat, isectList.length);
    const kc = new THREE.Color();
    isectList.forEach(([kx, kz], i) => {
      vPos.set(kx, 0.074, kz);
      const rr0 = 1.0 + ((i * 17) % 5) * 0.13;
      vScl.set(rr0, 1, rr0 * (0.9 + ((i * 7) % 3) * 0.06));
      m4.compose(vPos, qId, vScl);
      knobInst.setMatrixAt(i, m4);
      if (i % 3 === 0) kc.setHex(0xb9cf9a);        // 花坛底色的圆
      else if (i % 3 === 1) kc.setHex(0xe6dcc4);   // 暖米铺装
      else kc.setHex(0xdfd7c4);
      knobInst.setColorAt(i, kc);
    });
    knobInst.instanceMatrix.needsUpdate = true;
    if (knobInst.instanceColor) knobInst.instanceColor.needsUpdate = true;
    knobInst.receiveShadow = true;
    world.add(knobInst);
  }

  /* ---------- 路灯：主次路两侧等距排灯，白天是细杆，夜里是一串暖光 ---------- */
  const lampPts = [];
  const lampGap = 11.5;
  xLines.forEach(({ x: lx, w }) => {
    for (let lz = coreZN + 5.5; lz < coreZS - 4.5; lz += lampGap) {
      lampPts.push([lx - w / 2 - 0.3, lz]);
      lampPts.push([lx + w / 2 + 0.3, lz]);
    }
  });
  zLines.forEach(({ z: lz, w }) => {
    for (let lx = -coreX + 5.5; lx < coreX - 4.5; lx += lampGap) {
      lampPts.push([lx, lz - w / 2 - 0.3]);
      lampPts.push([lx, lz + w / 2 + 0.3]);
    }
  });
  if (lampPts.length) {
    const lampPoleGeo = new THREE.CylinderGeometry(0.022, 0.032, 0.54, 5);
    lampPoleGeo.translate(0, 0.27, 0);
    const lampHeadGeo = new THREE.BoxGeometry(0.12, 0.05, 0.085);
    lampHeadGeo.translate(0.155, 0.512, 0);
    const lampPoleMat = makeMat({ day: 0x89909a, night: 0x515861 }, { rough: 0.6 });
    const lampHeadMat = makeMat({ day: 0xf7eed6, night: 0xffd79a }, { rough: 0.5, glow: 1.0, emissiveColor: 0xffc46b });
    const lampPoleInst = new THREE.InstancedMesh(lampPoleGeo, lampPoleMat, lampPts.length);
    const lampHeadInst = new THREE.InstancedMesh(lampHeadGeo, lampHeadMat, lampPts.length);
    const qLamp = new THREE.Quaternion();
    const Y_UP = new THREE.Vector3(0, 1, 0);
    lampPts.forEach(([lx, lz], i) => {
      const flip = i % 2 === 1;
      qLamp.setFromAxisAngle(Y_UP, flip ? Math.PI : 0);
      vPos.set(lx, 0.10, lz);
      vScl.set(1, 1, 1);
      m4.compose(vPos, qLamp, vScl);
      lampPoleInst.setMatrixAt(i, m4);
      lampHeadInst.setMatrixAt(i, m4);
    });
    lampPoleInst.instanceMatrix.needsUpdate = true;
    lampHeadInst.instanceMatrix.needsUpdate = true;
    lampHeadInst.castShadow = true;
    world.add(lampPoleInst);
    world.add(lampHeadInst);
  }

  /* ---------- 曲线道路：环城路 + 出城放射大道 + 弧形干道 ---------- */
  // 纯方格的城太"纸面"，加一圈环城路、四条出城弯道和两条弧形干道，让路网有弧度。
  const curveRoadSegs = [];      // 用于建筑/树木让位
  const curveRoadWidths = [];
  function ribbon(pts, width, y) {
    const pos = [];
    for (let i = 0; i < pts.length - 1; i++) {
      const [x0, z0] = pts[i], [x1, z1] = pts[i + 1];
      const dx = x1 - x0, dz = z1 - z0, len = Math.hypot(dx, dz) || 1e-6;
      const nx = (-dz / len) * width * 0.5, nz = (dx / len) * width * 0.5;
      pos.push(x0 + nx, y, z0 + nz, x0 - nx, y, z0 - nz, x1 + nx, y, z1 + nz);
      pos.push(x0 - nx, y, z0 - nz, x1 - nx, y, z1 - nz, x1 + nx, y, z1 + nz);
      curveRoadSegs.push([x0, z0, x1, z1]);
      curveRoadWidths.push(width);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    geo.computeVertexNormals();
    const m = new THREE.Mesh(geo, roadMat);
    m.receiveShadow = true;
    world.add(m);
    return m;
  }
  function bezier(p0, p1, p2, n = 22) {
    const out = [];
    for (let i = 0; i <= n; i++) {
      const t = i / n, u = 1 - t;
      out.push([
        u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
        u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1],
      ]);
    }
    return out;
  }
  function nearCurveRoad(x, z, extra = 0) {
    for (let i = 0; i < curveRoadSegs.length; i++) {
      if (distToSeg(x, z, curveRoadSegs[i]) < curveRoadWidths[i] * 0.5 + extra) return true;
    }
    return false;
  }

  // 环城路：贴着护城河外侧一圈（略高于城墙保护带内的空地）
  const moatOffRoad = 1.95, moatWRoad = 1.35;
  const ringOff = moatOffRoad + moatWRoad / 2 + 1.5;
  {
    const outerW = (whw + ringOff + 0.75) * 2, outerD = (whd + ringOff + 0.75) * 2;
    const innerW = (whw + ringOff - 0.75) * 2, innerD = (whd + ringOff - 0.75) * 2;
    const shape = new THREE.Shape();
    shape.moveTo(-outerW / 2, -outerD / 2);
    shape.lineTo(outerW / 2, -outerD / 2);
    shape.lineTo(outerW / 2, outerD / 2);
    shape.lineTo(-outerW / 2, outerD / 2);
    shape.closePath();
    const hole = new THREE.Path();
    hole.moveTo(-innerW / 2, -innerD / 2);
    hole.lineTo(-innerW / 2, innerD / 2);
    hole.lineTo(innerW / 2, innerD / 2);
    hole.lineTo(innerW / 2, -innerD / 2);
    hole.closePath();
    shape.holes.push(hole);
    const geo = new THREE.ShapeGeometry(shape);
    geo.rotateX(-Math.PI / 2);
    const ring = new THREE.Mesh(geo, roadMat);
    ring.position.set(wcx, 0.045, wcz);
    ring.receiveShadow = true;
    world.add(ring);
    // 环城路也登记为让位走廊（四边各切几段）
    const halfOw = outerW / 2, halfOd = outerD / 2;
    for (let s = -halfOw; s < halfOw; s += 6) {
      curveRoadSegs.push([wcx + s, wcz - halfOd, wcx + Math.min(s + 6, halfOw), wcz - halfOd]);
      curveRoadWidths.push(2.4);
      curveRoadSegs.push([wcx + s, wcz + halfOd, wcx + Math.min(s + 6, halfOw), wcz + halfOd]);
      curveRoadWidths.push(2.4);
    }
    for (let s = -halfOd; s < halfOd; s += 6) {
      curveRoadSegs.push([wcx - halfOw, wcz + s, wcx - halfOw, wcz + Math.min(s + 6, halfOd)]);
      curveRoadWidths.push(2.4);
      curveRoadSegs.push([wcx + halfOw, wcz + s, wcx + halfOw, wcz + Math.min(s + 6, halfOd)]);
      curveRoadWidths.push(2.4);
    }
  }

  // 四条出城大道：从城门出去后带一点弧度甩向四角
  {
    const gS = project(WALL.south, 108.9452), gN = project(WALL.north, 108.9452);
    const gW = project(34.2611, WALL.west), gE = project(34.2611, WALL.east);
    const edgeX = coreX - 1.5, edgeZ = coreZS - 1.5;
    ribbon(bezier([gS[0], gS[1] + ringOff + 1.2], [gS[0] + 4, gS[1] + 16], [gS[0] + 13, edgeZ - 6], 26), 2.5, 0.05);
    ribbon(bezier([gN[0], gN[1] - ringOff - 1.2], [gN[0] - 5, gN[1] - 15], [gN[0] - 16, -edgeZ + 6], 26), 2.5, 0.05);
    ribbon(bezier([gW[0] - ringOff - 1.2, gW[1]], [gW[0] - 15, gW[1] - 3], [-edgeX + 6, gW[1] - 16], 24), 2.3, 0.05);
    ribbon(bezier([gE[0] + ringOff + 1.2, gE[1]], [gE[0] + 15, gE[1] + 4], [edgeX - 6, gE[1] + 17], 24), 2.3, 0.05);
  }

  // 两条弧形干道：以钟楼为圆心铺大半径弧，把方格网切开
  function arcRoad(cx, cz, r, a0, a1, width, n = 40) {
    const pts = [];
    for (let i = 0; i <= n; i++) {
      const a = a0 + (a1 - a0) * (i / n);
      pts.push([cx + Math.cos(a) * r, cz + Math.sin(a) * r]);
    }
    return ribbon(pts, width, 0.048);
  }
  arcRoad(zx0, zz0, Math.min(PW, PD) * 0.30, rad(18), rad(112), 2.2, 44);
  arcRoad(zx0, zz0, Math.min(PW, PD) * 0.40, rad(96), rad(196), 2.0, 44);

  /* ---------- 公园绿地与湖泊贴片 ---------- */
  PARKS.forEach((p) => {
    world.add(flatEllipse(p.x, p.z, p.rxU, p.rzU, grassMat, 0.10, 0.05, p.idx + 11));
    if (p.lakeObj) {
      world.add(flatEllipse(p.lakeObj.x, p.lakeObj.z, p.lakeObj.rx * 1.1, p.lakeObj.rz * 1.1, grassDeepMat, 0.115, 0.06, p.idx + 31));
      world.add(flatEllipse(p.lakeObj.x, p.lakeObj.z, p.lakeObj.rx, p.lakeObj.rz, waterMat, 0.135, 0.07, p.idx + 31));
    }
  });

  const [, bzTop] = project(34.2235, 0);
  const [, bzBot] = project(34.2005, 0);
  const bhcLen = bzBot - bzTop;
  const bhcCarpet = new THREE.Mesh(new THREE.BoxGeometry(3.4, 0.05, bhcLen), makeMat({ day: 0xeadcc4, night: 0x3a4156 }));
  bhcCarpet.position.set(bhcAxisX, 0.11, (bzTop + bzBot) / 2);
  bhcCarpet.receiveShadow = true;
  world.add(bhcCarpet);
  addGroundHalo(world, bhcAxisX, (bzTop + bzBot) / 2, 3.3, bhcLen, 0.17, stripMat);

  const lanternGeo = new THREE.SphereGeometry(0.14, 8, 6);
  const lanternSpots = [];
  for (let z = bzTop + 2.5; z < bzBot - 2.5; z += 2.3) {
    lanternSpots.push([bhcAxisX - 1.35, z], [bhcAxisX + 1.35, z]);
  }

  /* ---------- 明城墙 + 护城河 + 环城公园 ---------- */
  const wallM = makeMat(C.stone, { rough: 1 });
  const wallTopM = makeMat(C.stone2, { rough: 1 });
  const wallH = 1.75, wallT = 1.0, moatOffU = 1.95, moatW = 1.35;

  const beltOuterW = (whw + moatOffU + 2.1) * 2, beltOuterD = (whd + moatOffU + 2.1) * 2;
  const beltInnerW = Math.max(1, (whw - wallT / 2 - 0.12) * 2);
  const beltInnerD = Math.max(1, (whd - wallT / 2 - 0.12) * 2);
  const beltShape = new THREE.Shape();
  beltShape.moveTo(-beltOuterW / 2, -beltOuterD / 2);
  beltShape.lineTo(beltOuterW / 2, -beltOuterD / 2);
  beltShape.lineTo(beltOuterW / 2, beltOuterD / 2);
  beltShape.lineTo(-beltOuterW / 2, beltOuterD / 2);
  beltShape.closePath();
  const holeP = new THREE.Path();
  holeP.moveTo(-beltInnerW / 2, -beltInnerD / 2);
  holeP.lineTo(-beltInnerW / 2, beltInnerD / 2);
  holeP.lineTo(beltInnerW / 2, beltInnerD / 2);
  holeP.lineTo(beltInnerW / 2, -beltInnerD / 2);
  holeP.closePath();
  beltShape.holes.push(holeP);
  const beltGeo = new THREE.ShapeGeometry(beltShape);
  beltGeo.rotateX(-Math.PI / 2);
  const beltMesh = new THREE.Mesh(beltGeo, grassDeepMat);
  beltMesh.position.set(wcx, 0.11, wcz);
  beltMesh.receiveShadow = true;
  world.add(beltMesh);

  [
    [(whw + moatOffU) * 2 + moatW, moatW, wcx, wcz - (whd + moatOffU)],
    [(whw + moatOffU) * 2 + moatW, moatW, wcx, wcz + (whd + moatOffU)],
    [moatW, (whd + moatOffU) * 2 + moatW, wx0 - moatOffU, wcz],
    [moatW, (whd + moatOffU) * 2 + moatW, wx1 + moatOffU, wcz],
  ].forEach(([w, d, x, z]) => {
    const m = new THREE.Mesh(new THREE.BoxGeometry(w, 0.05, d), waterMat);
    m.position.set(x, 0.125, z);
    m.receiveShadow = true;
    world.add(m);
  });

  const corners4 = [[wx0, wz1], [wx1, wz1], [wx1, wz0], [wx0, wz0]];
  for (let i = 0; i < 4; i++) {
    const [x1, z1] = corners4[i], [x2, z2] = corners4[(i + 1) % 4];
    const len = Math.hypot(x2 - x1, z2 - z1);
    const ang = Math.atan2(z2 - z1, x2 - x1);
    const seg = new THREE.Mesh(new THREE.BoxGeometry(len, wallH, wallT), wallM);
    seg.position.set((x1 + x2) / 2, wallH / 2 + 0.06, (z1 + z2) / 2);
    seg.rotation.y = -ang;
    seg.castShadow = true; seg.receiveShadow = true;
    world.add(seg);

    const top = new THREE.Mesh(new THREE.BoxGeometry(len, 0.12, wallT + 0.12), wallTopM);
    top.position.set((x1 + x2) / 2, wallH + 0.12, (z1 + z2) / 2);
    top.rotation.y = -ang;
    world.add(top);

    // 墙顶灯带沿墙中心内侧/外侧走：直接放墙顶外沿（z/x 已按角度定位）
    const nx = Math.sin(ang), nz = Math.cos(ang);
    const outSign = (i === 0 || i === 3) ? -1 : 1;
    const strip = new THREE.Mesh(new THREE.BoxGeometry(len, 0.06, 0.07), stripMat);
    strip.position.set(
      (x1 + x2) / 2 + nx * outSign * (wallT * 0.45),
      wallH + 0.2,
      (z1 + z2) / 2 + nz * outSign * (wallT * 0.45),
    );
    strip.rotation.y = -ang;
    world.add(strip);

    const n = Math.floor(len / 6.2);
    for (let j = 1; j < n; j++) {
      const t = j / n;
      const px = x1 + (x2 - x1) * t, pz = z1 + (z2 - z1) * t;
      if (Math.hypot(px - zx0, pz - zz0) < 6) continue;
      bx(world, wallT + 0.42, 0.5, wallT + 0.42, wallTopM, px, wallH + 0.35, pz);
      const f = new THREE.Mesh(makeFrameGeo(), stripMat);
      f.scale.set(wallT + 0.45, 0.05, wallT + 0.45);
      f.position.set(px, wallH + 0.61, pz);
      world.add(f);
    }
  }

  const cornerM = makeMat(C.stone2);
  const towerM = makeMat(C.tileGrey);
  [[wx0, wz0], [wx1, wz0], [wx1, wz1], [wx0, wz1]].forEach(([x, z]) => {
    bx(world, 1.7, wallH * 1.18, 1.7, cornerM, x, wallH * 0.59 + 0.05, z);
    roofPyramid(world, 2.3, 1.05, 2.3, towerM, x, wallH * 1.18 - 0.05, z);
  });

  /* ---------- 城门石拱桥：起拱桥面 + 栏杆 + 桥头灯 ---------- */
  const bridgeMat = makeMat(C.stone2, { rough: 0.92 });
  const bridgeRailMat = makeMat({ day: 0xf1ead9, night: 0xd6cdb8 }, { rough: 0.8 });
  const bridgeLampMat = makeMat({ day: 0xfff4d8, night: 0xffd88a }, { glow: 2.0, emissiveColor: 0xffc76b });
  function archBridge(cx, cz, len, width, dir, rise = 0.4) {
    const steps = 10, segLen = len / steps;
    for (let i = 0; i < steps; i++) {
      const t = (i + 0.5) / steps;
      const y = 0.1 + rise * Math.sin(Math.PI * t);
      const ang = Math.atan2(rise * Math.PI * Math.cos(Math.PI * t), len);
      const off = (t - 0.5) * len;
      const deck = new THREE.Mesh(
        new THREE.BoxGeometry(dir === 'z' ? width : segLen * 1.06, 0.09, dir === 'z' ? segLen * 1.06 : width),
        bridgeMat,
      );
      if (dir === 'z') { deck.position.set(cx, y, cz + off); deck.rotation.x = ang; }
      else { deck.position.set(cx + off, y, cz); deck.rotation.z = -ang; }
      deck.castShadow = true; deck.receiveShadow = true;
      world.add(deck);
      [-1, 1].forEach((sgn) => {
        const rail = new THREE.Mesh(
          new THREE.BoxGeometry(dir === 'z' ? 0.09 : segLen * 1.04, 0.16, dir === 'z' ? segLen * 1.04 : 0.09),
          bridgeRailMat,
        );
        if (dir === 'z') { rail.position.set(cx + sgn * (width / 2 - 0.06), y + 0.12, cz + off); rail.rotation.x = ang; }
        else { rail.position.set(cx + off, y + 0.12, cz + sgn * (width / 2 - 0.06)); rail.rotation.z = -ang; }
        world.add(rail);
      });
    }
    [-1, 1].forEach((sgn) => {
      [-1, 1].forEach((side) => {
        const px = dir === 'z' ? cx + side * (width / 2 + 0.06) : cx + sgn * (len / 2 + 0.1);
        const pz = dir === 'z' ? cz + sgn * (len / 2 + 0.1) : cz + side * (width / 2 + 0.06);
        bx(world, 0.12, 0.34, 0.12, bridgeRailMat, px, 0.1, pz);
        const cap = new THREE.Mesh(new THREE.SphereGeometry(0.075, 8, 6), bridgeLampMat);
        cap.position.set(px, 0.47, pz);
        world.add(cap);
      });
    });
  }

  [
    { la: WALL.south, lo: 108.9452, horiz: true },
    { la: WALL.north, lo: 108.9452, horiz: true },
    { la: 34.2611, lo: WALL.west, horiz: false },
    { la: 34.2611, lo: WALL.east, horiz: false },
  ].forEach((g) => {
    const [x, z] = project(g.la, g.lo);
    const w = g.horiz ? 2.8 : 1.8, d = g.horiz ? 1.8 : 2.8;
    bx(world, w, wallH * 1.35, d, wallM, x, wallH * 0.675 + 0.05, z);
    roofPyramid(world, w + 0.55, 1.15, d + 0.55, towerM, x, wallH * 1.35 - 0.05, z);
    // 跨护城河的石拱桥：起拱桥面 + 栏杆 + 桥头灯
    const bxOff = g.horiz ? 0 : (g.lo === WALL.west ? -2.0 : 2.0);
    const bzOff = g.horiz ? (g.la === WALL.south ? 2.0 : -2.0) : 0;
    archBridge(x + bxOff, z + bzOff, 8.0, 2.6, g.horiz ? 'z' : 'x', 0.42);
  });

  /* ---------- 建筑白模 ---------- */
  onStatus('正在铺街区方柱与灯带…');
  // 夜景楼体：暖象牙白微发光，像灯光下的建筑模型，而不是黑漆漆的块
  const bldgMat = makeMat({ day: 0xffffff, night: 0xf2e6cf }, { rough: 0.85, glow: 1.0, emissiveColor: 0xffb765 });
  const padMat = makeMat(C.blockPad, { rough: 1 });
  const boxes = [];
  const pads = [];
  const greenPlots = [];      // 不盖楼的街区：改成公园绿地（有的带小水塘），让外城透气
  const greenMoundSpots = [];  // 绿地街区里的缓丘位置（稍后统一生成）
  const pondList = [];        // 小水塘：种树时要避开水面
  const courtyardTrees = [];   // [x, z] 庭院/楼缝树簇候选点
  const boxGeo = new THREE.BoxGeometry(1, 1, 1);
  boxGeo.translate(0, 0.5, 0);

  const occ = new Map();
  const keyOf = (x, z) => `${Math.floor(x)}_${Math.floor(z)}`;
  function markOcc(x, z, w, d) {
    for (let gx = Math.floor((x - w / 2) / 1); gx <= Math.floor((x + w / 2) / 1); gx++) {
      for (let gz = Math.floor((z - d / 2) / 1); gz <= Math.floor((z + d / 2) / 1); gz++) {
        occ.set(`${gx}_${gz}`, true);
      }
    }
  }
  const isOcc = (x, z) => occ.has(keyOf(x, z));

  // 一个楼体位置能不能放：避开景点净空、公园（含四个角）、校园、地铁走廊、城墙绿带
  const boxClear = (x, z, w, d) => {
    const halfDiagU = Math.hypot(w, d) * 0.5;
    if (nearClearLandmark(x, z, halfDiagU * U * 0.85)) return false;
    if (inCampus(x, z, halfDiagU)) return false;
    if (inPark(x, z, 1.0)) return false;
    if (inPark(x - w / 2, z - d / 2, 1.0) || inPark(x + w / 2, z - d / 2, 1.0)
      || inPark(x - w / 2, z + d / 2, 1.0) || inPark(x + w / 2, z + d / 2, 1.0)) return false;
    if (onBhcAxis(x, z) || onBhcAxis(x - w / 2, z) || onBhcAxis(x + w / 2, z)) return false;
    if (nearMetro(x, z, 1.0 + Math.min(w, d) * 0.5)) return false;
    if (nearCurveRoad(x, z, halfDiagU * 0.85 + 0.15)) return false;
    const off = wallOffsetM(x, z);
    if (off > -2.2 * U && off < 4.4 * U) return false;
    return true;
  };

  const mixcClear = CLEAR_M.find((c) => c.id === 'mixc');
  const pushBox = (x, z, w, d, h, opt = {}) => {
    if (w < 0.7 || d < 0.7 || h <= 0.1) return false;
    if (!boxClear(x, z, w, d)) return false;
    boxes.push({ x, z, w, d, h, yaw: opt.yaw || 0, y0: opt.y0 !== undefined ? opt.y0 : 0.095 });
    markOcc(x, z, w + 0.3, d + 0.3);
    return true;
  };
  // 高层做退台：下段裙房 + 收进去的上段，体量不再是一根死板方柱
  const pushTower = (x, z, w, d, h) => {
    const yaw = rr(-0.12, 0.12);
    if (!pushBox(x, z, w, d, h * 0.6, { yaw })) return false;
    const w2 = w * rr(0.54, 0.7), d2 = d * rr(0.54, 0.7);
    boxes.push({
      x: x + rr(-0.2, 0.2), z: z + rr(-0.2, 0.2),
      w: w2, d: d2, h: h * rr(0.45, 0.68),
      yaw: yaw + rr(-0.08, 0.08), y0: 0.095 + h * 0.6,
    });
    return true;
  };

  // 以相邻两条道路的内缘为一个街区，按街区做整体肌理（不再散撒小方盒）
  for (let xi = 0; xi < xLines.length - 1; xi++) {
    const rxA = xLines[xi], rxB = xLines[xi + 1];
    const spanX = (rxB.x - rxB.w / 2) - (rxA.x + rxA.w / 2);
    if (spanX < 4.5) continue;
    const cellX = (rxA.x + rxB.x) / 2;

    for (let zi = 0; zi < zLines.length - 1; zi++) {
      const rzA = zLines[zi], rzB = zLines[zi + 1];
      const spanZ = (rzB.z - rzB.w / 2) - (rzA.z + rzA.w / 2);
      if (spanZ < 4.5) continue;
      const cellZ = (rzA.z + rzB.z) / 2;

      if (Math.abs(cellX) + spanX / 2 > coreX) continue;
      if (cellZ - spanZ / 2 < coreZN || cellZ + spanZ / 2 > coreZS) continue;

      const inWallBlock = Math.abs(cellX - wcx) < whw - 1 && Math.abs(cellZ - wcz) < whd - 1;
      const beforeCount = boxes.length;

      if (inWallBlock) {
        // 明城内：低矮四合院 / 胡同排屋（低、齐、密，和城外高层拉开反差）
        const horiz = rnd() < 0.5;
        const lanes = 3;
        const pitchIn = spanZ / lanes;
        for (let l = 0; l < lanes; l++) {
          const oz = -spanZ / 2 + pitchIn * (l + 0.5);
          if (horiz) {
            const segW = (spanX - 0.6) / 2;
            [-0.25, 0.25].forEach((s) => {
              pushBox(cellX + s * spanX * 0.95, cellZ + oz, segW - 0.35, pitchIn * 0.62, rr(0.42, 0.85), { yaw: rr(-0.04, 0.04) });
            });
          } else {
            const segD = (spanZ - 0.6) / 2;
            [-0.25, 0.25].forEach((s) => {
              pushBox(cellX + oz * (spanX / spanZ), cellZ + s * spanZ * 0.95, pitchIn * 0.62, segD - 0.35, rr(0.42, 0.85), { yaw: rr(-0.04, 0.04) });
            });
          }
        }
        courtyardTrees.push([cellX, cellZ]);
      } else if (blobNoise(xi * 0.42, zi * 0.42) > 0.70) {
        // 明城外留白：约三成以上街区不盖楼，改成公园绿地（草坪 + 成簇树，部分带小水塘）。
        // 整片底板不再被楼塞满，远看有疏有密，接近南京那类干净沙盘的观感。
        const gw = spanX * 0.97, gd = spanZ * 0.97;
        const gOff = wallOffsetM(cellX, cellZ);
        if (!inPark(cellX, cellZ, 1.0) && !(gOff > -2.5 * U && gOff < 5.0 * U)) {
          greenPlots.push({ x: cellX, z: cellZ, w: gw, d: gd });
        }
        const prx = Math.min(gw, gd) * rr(0.26, 0.34);
        if (rnd() < 0.34 && prx > 0.85) {
          pondList.push({
            x: cellX + rr(-0.08, 0.08) * gw,
            z: cellZ + rr(-0.08, 0.08) * gd,
            rx: prx, rz: prx * rr(0.72, 1.0),
          });
        }
        const gN = Math.max(3, Math.round(gw * gd * 0.36));
        for (let t = 0; t < gN; t++) {
          courtyardTrees.push([cellX + rr(-0.36, 0.36) * gw, cellZ + rr(-0.36, 0.36) * gd]);
        }
        // 大一点的绿地随机起个缓丘，绿地街区不再是一块平板
        if (gw > 5 && gd > 5 && rnd() < 0.55) {
          greenMoundSpots.push({
            x: cellX + rr(-0.18, 0.18) * gw,
            z: cellZ + rr(-0.18, 0.18) * gd,
            r: rr(1.8, Math.min(3.8, Math.min(gw, gd) * 0.42)),
            h: rr(0.35, 0.8),
          });
        }
      } else {
        const tRoll = rnd();
        const tpl = tRoll < 0.34 ? 'slabs' : (tRoll < 0.64 ? 'ring' : 'towers');
        const nearMixc = Math.hypot(cellX - mixcClear.x, cellZ - mixcClear.z) < 16;
        const nearXiaozhai = Math.hypot(cellX - zx0, cellZ - (zz0 - 3.5 * pitch)) < 14;
        // 楼高按"片区"起伏：同一片里高度接近、片区之间拉开档次，天际线才有层次
        const hZone = blobNoise(xi * 0.21 + 7.7, zi * 0.21 + 3.1);
        const bhBase = (nearMixc || nearXiaozhai)
          ? rr(2.2, 4.0)
          : 0.85 + hZone * 2.2 + rr(-0.12, 0.12);

        if (tpl === 'slabs') {
          // 条式板楼 2 排（体量更厚实、数量更少），中间留一条绿化带
          const alongX = spanX >= spanZ;
          const across = alongX ? spanZ : spanX;
          // 大合块多排几栋，避免大块底板空着像停车场
          const rows = across > 14 ? 3 : 2;
          const step = across / rows;
          const thick = Math.min(3.0, step * 0.5);
          const major = (alongX ? spanX : spanZ) * rr(0.66, 0.82);
          for (let j = 0; j < rows; j++) {
            const o = (j - (rows - 1) / 2) * step;
            const x = alongX ? cellX + rr(-0.15, 0.15) : cellX + o;
            const z = alongX ? cellZ + o : cellZ + rr(-0.15, 0.15);
            pushBox(x, z, alongX ? major : thick, alongX ? thick : major, bhBase * rr(0.86, 1.18), { yaw: rr(-0.1, 0.1) });
          }
          // 中间绿带种一小排树
          for (const s of [-0.22, 0.22]) {
            courtyardTrees.push([alongX ? cellX + s * major : cellX, alongX ? cellZ : cellZ + s * major]);
          }
        } else if (tpl === 'ring') {
          // 沿街合院环廊：四周长条围出内院，内院种树
          const tSide = rr(1.8, 2.3);
          const oz = spanZ / 2 - tSide / 2 - 0.25;
          const ox = spanX / 2 - tSide / 2 - 0.25;
          pushBox(cellX, cellZ - oz, spanX * 0.86, tSide, bhBase * rr(0.88, 1.15), { yaw: rr(-0.07, 0.07) });
          pushBox(cellX, cellZ + oz, spanX * 0.86, tSide, bhBase * rr(0.88, 1.15), { yaw: rr(-0.07, 0.07) });
          const sideLen = spanZ - tSide * 2 - 0.9;
          if (rnd() < 0.82) pushBox(cellX - ox, cellZ, tSide, sideLen, bhBase * rr(0.85, 1.1), { yaw: rr(-0.07, 0.07) });
          if (rnd() < 0.68) pushBox(cellX + ox, cellZ, tSide, sideLen, bhBase * rr(0.85, 1.1), { yaw: rr(-0.07, 0.07) });
          courtyardTrees.push([cellX - 0.8, cellZ], [cellX + 0.8, cellZ]);
        } else {
          // 组团高层：大块多放一栋，留大面积广场/绿地
          const tCount = spanX > 14 || spanZ > 14 ? 3 : 2;
          const spots = [[-1, -1], [1, -1], [1, 1], [-1, 1]].sort(() => rnd() - 0.5).slice(0, tCount);
          spots.forEach(([sx, sz]) => {
            const w = rr(2.4, 3.8), d = rr(2.4, 3.8);
            pushTower(cellX + sx * spanX * 0.23, cellZ + sz * spanZ * 0.23, w, d, bhBase * rr(0.95, 1.45));
          });
          courtyardTrees.push([cellX, cellZ]);
        }
      }

      // 街区内至少有一栋楼才铺米色街区底板（否则留作干净的地面/广场）
      if (boxes.length > beforeCount) {
        const off = wallOffsetM(cellX, cellZ);
        if (!(inPark(cellX, cellZ, 1.1)) && !(off > -2.5 * U && off < 5.0 * U)) {
          pads.push({ x: cellX, z: cellZ, w: spanX, d: spanZ });
        }
      }
    }
  }

  const padGeo = makeRoundedSlabGeo(0.14, 0.05);
  const padInst = new THREE.InstancedMesh(padGeo, padMat, pads.length);
  pads.forEach((p, i) => {
    vPos.set(p.x, 0.05, p.z);
    vScl.set(p.w, 1, p.d);
    m4.compose(vPos, qId, vScl);
    padInst.setMatrixAt(i, m4);
  });
  padInst.instanceMatrix.needsUpdate = true;
  padInst.receiveShadow = true;
  world.add(padInst);

  // 绿地街区：铺一层草坪（和街区底板同高，避免接缝穿模），带水塘的再叠一圈深绿岸 + 水面
  if (greenPlots.length) {
    const gGeo = makeRoundedSlabGeo(0.2, 0.05);
    const gInst = new THREE.InstancedMesh(gGeo, grassMat, greenPlots.length);
    greenPlots.forEach((g, i) => {
      vPos.set(g.x, 0.05, g.z);
      vScl.set(g.w, 1, g.d);
      m4.compose(vPos, qId, vScl);
      gInst.setMatrixAt(i, m4);
    });
    gInst.instanceMatrix.needsUpdate = true;
    gInst.receiveShadow = true;
    world.add(gInst);
  }
  pondList.forEach((pd, i) => {
    world.add(flatEllipse(pd.x, pd.z, pd.rx * 1.18, pd.rz * 1.18, grassDeepMat, 0.112, 0.05, 400 + i));
    world.add(flatEllipse(pd.x, pd.z, pd.rx, pd.rz, waterMat, 0.128, 0.06, 400 + i));
  });

  const bldgInst = new THREE.InstancedMesh(boxGeo, bldgMat, boxes.length);
  const cTint = new THREE.Color();
  const frameList = [];
  const fGeo = makeFrameGeo();
  const qYaw = new THREE.Quaternion();
  const Y_AXIS = new THREE.Vector3(0, 1, 0);
  boxes.forEach((b, idx) => {
    vPos.set(b.x, b.y0 || 0.095, b.z);
    vScl.set(b.w, b.h, b.d);
    qYaw.setFromAxisAngle(Y_AXIS, b.yaw || 0);
    m4.compose(vPos, qYaw, vScl);
    bldgInst.setMatrixAt(idx, m4);
    const t = 0.87 + ((idx * 53) % 23) / 23 * 0.14;
    const warm = ((idx * 31) % 7) / 7;
    cTint.setRGB(t, t * (0.982 + warm * 0.014), t * (0.952 + warm * 0.042));
    bldgInst.setColorAt(idx, cTint);

    // 部分楼顶做灯带方框（白天是淡金边，晚上发光）
    if (b.h > 1.05 && ((idx * 97) % 100) < 34) {
      frameList.push({ x: b.x, z: b.z, w: b.w * 1.01, d: b.d * 1.01, y: (b.y0 || 0.095) + b.h + 0.02, yaw: b.yaw || 0 });
    }
  });
  bldgInst.instanceMatrix.needsUpdate = true;
  if (bldgInst.instanceColor) bldgInst.instanceColor.needsUpdate = true;
  bldgInst.castShadow = true;
  bldgInst.receiveShadow = true;
  world.add(bldgInst);

  /* ---------- 屋顶色块：灰瓦 / 陶土 / 灰绿混搭，别让整片城市都是白顶 ---------- */
  const roofPalette = [0xb3ab9b, 0xa37a63, 0x93a086, 0xc0b7a3, 0x8e9186];
  const capList = boxes.filter((b, idx) => b.h > 0.7 && ((idx * 61) % 100) < 30);
  const roofCapMat = makeMat({ day: 0xffffff, night: 0xd3ccbb }, { rough: 0.92 });
  const capInst = new THREE.InstancedMesh(boxGeo, roofCapMat, capList.length);
  capList.forEach((b, i) => {
    vPos.set(b.x, (b.y0 || 0.095) + b.h - 0.01, b.z);
    vScl.set(b.w * 1.035, 0.08, b.d * 1.035);
    qYaw.setFromAxisAngle(Y_AXIS, b.yaw || 0);
    m4.compose(vPos, qYaw, vScl);
    capInst.setMatrixAt(i, m4);
    cTint.setHex(roofPalette[i % roofPalette.length]);
    capInst.setColorAt(i, cTint);
  });
  capInst.instanceMatrix.needsUpdate = true;
  if (capInst.instanceColor) capInst.instanceColor.needsUpdate = true;
  capInst.receiveShadow = true;
  world.add(capInst);

  /* ---------- 楼体细节：基座勒脚 / 玻璃窗带 / 屋顶设备箱 ---------- */
  const plinthMat = makeMat({ day: 0xdad3c2, night: 0x7b7768 }, { rough: 0.92 });
  const bandMat = makeMat({ day: 0x8fa4b3, night: 0x2f4358 }, { rough: 0.4, glow: 0.35, emissiveColor: 0x8fc6ff });
  const gearMat = makeMat({ day: 0xcbc5b6, night: 0x63615a }, { rough: 0.9 });
  const plinthList = boxes.filter((b) => b.h > 0.45);
  const bandList = boxes.filter((b, i) => b.h > 1.45 && ((i * 37) % 100) < 58);
  const gearList = boxes.filter((b, i) => b.h > 0.85 && ((i * 71) % 100) < 26);
  const plinthInst = new THREE.InstancedMesh(boxGeo, plinthMat, Math.max(1, plinthList.length));
  plinthList.forEach((b, i) => {
    vPos.set(b.x, (b.y0 || 0.095) - 0.004, b.z);
    vScl.set(b.w * 1.07, 0.11, b.d * 1.07);
    qYaw.setFromAxisAngle(Y_AXIS, b.yaw || 0);
    m4.compose(vPos, qYaw, vScl);
    plinthInst.setMatrixAt(i, m4);
  });
  plinthInst.count = plinthList.length;
  plinthInst.instanceMatrix.needsUpdate = true;
  plinthInst.receiveShadow = true;
  world.add(plinthInst);
  const bandInst = new THREE.InstancedMesh(boxGeo, bandMat, Math.max(1, bandList.length));
  bandList.forEach((b, i) => {
    vPos.set(b.x, (b.y0 || 0.095) + b.h * 0.52, b.z);
    vScl.set(b.w * 1.012, 0.1, b.d * 1.012);
    qYaw.setFromAxisAngle(Y_AXIS, b.yaw || 0);
    m4.compose(vPos, qYaw, vScl);
    bandInst.setMatrixAt(i, m4);
  });
  bandInst.count = bandList.length;
  bandInst.instanceMatrix.needsUpdate = true;
  world.add(bandInst);
  const gearInst = new THREE.InstancedMesh(boxGeo, gearMat, Math.max(1, gearList.length));
  gearList.forEach((b, i) => {
    const gs = 0.26 + (i % 5) * 0.045;
    vPos.set(b.x + ((i % 3) - 1) * b.w * 0.16, (b.y0 || 0.095) + b.h, b.z + ((i % 2) ? 1 : -1) * b.d * 0.14);
    vScl.set(b.w * gs, 0.12 + (i % 4) * 0.045, b.d * gs);
    qYaw.setFromAxisAngle(Y_AXIS, b.yaw || 0);
    m4.compose(vPos, qYaw, vScl);
    gearInst.setMatrixAt(i, m4);
  });
  gearInst.count = gearList.length;
  gearInst.instanceMatrix.needsUpdate = true;
  gearInst.castShadow = true;
  world.add(gearInst);

  const roofStripMat = new THREE.MeshStandardMaterial({
    color: 0xe9d29b, emissive: 0xffc76b, emissiveIntensity: 0.25, roughness: 0.6,
  });
  const roofInst = new THREE.InstancedMesh(fGeo, roofStripMat, frameList.length);
  frameList.forEach((f, idx) => {
    vPos.set(f.x, f.y, f.z);
    vScl.set(f.w, 0.055, f.d);
    qYaw.setFromAxisAngle(Y_AXIS, f.yaw || 0);
    m4.compose(vPos, qYaw, vScl);
    roofInst.setMatrixAt(idx, m4);
  });
  roofInst.instanceMatrix.needsUpdate = true;
  world.add(roofInst);

  /* ---------- 地铁彩色线 + 站点圆点 ---------- */
  const metroMats = [];
  metroDefs.forEach((ln) => {
    const mat = new THREE.MeshStandardMaterial({
      color: ln.color, emissive: ln.color, emissiveIntensity: 0.22, roughness: 0.5,
    });
    metroMats.push(mat);
    const segGeo = new THREE.BoxGeometry(1, 1, 1);
    segGeo.translate(0, 0.5, 0);
    const inst = new THREE.InstancedMesh(segGeo, mat, ln.pts.length - 1);
    const q = new THREE.Quaternion();
    for (let i = 0; i < ln.pts.length - 1; i++) {
      const a = ln.pts[i], b = ln.pts[i + 1];
      const dx = b.x - a.x, dz = b.z - a.z;
      const len = Math.hypot(dx, dz);
      q.setFromAxisAngle(new THREE.Vector3(0, 1, 0), -Math.atan2(dz, dx));
      vPos.set((a.x + b.x) / 2, 0.088, (a.z + b.z) / 2);
      vScl.set(len + 0.08, 0.04, 0.26);
      m4.compose(vPos, q, vScl);
      inst.setMatrixAt(i, m4);
    }
    inst.instanceMatrix.needsUpdate = true;
    world.add(inst);
  });

  const allStops = [];
  metroDefs.forEach((ln) => {
    ln.pts.forEach((p) => allStops.push({ x: p.x, z: p.z, inter: p.inter }));
  });
  const outerDisc = new THREE.CylinderGeometry(0.40, 0.40, 0.05, 20);
  outerDisc.translate(0, 0.5, 0);
  const innerDisc = new THREE.CylinderGeometry(0.22, 0.22, 0.05, 16);
  innerDisc.translate(0, 0.5, 0);
  const whiteDotMat = new THREE.MeshBasicMaterial({ color: 0xffffff });
  const dotOuter = new THREE.InstancedMesh(outerDisc, whiteDotMat, allStops.length);
  allStops.forEach((s, i) => {
    vPos.set(s.x, 0.10, s.z);
    const k = s.inter ? 1.34 : 1.0;
    vScl.set(k, 1, k);
    m4.compose(vPos, qId, vScl);
    dotOuter.setMatrixAt(i, m4);
  });
  dotOuter.instanceMatrix.needsUpdate = true;
  world.add(dotOuter);
  metroDefs.forEach((ln) => {
    const colorMat = new THREE.MeshBasicMaterial({ color: ln.color });
    const inst = new THREE.InstancedMesh(innerDisc, colorMat, ln.pts.length);
    ln.pts.forEach((p, i) => {
      vPos.set(p.x, 0.152, p.z);
      vScl.set(1, 1, 1);
      m4.compose(vPos, qId, vScl);
      inst.setMatrixAt(i, m4);
    });
    inst.instanceMatrix.needsUpdate = true;
    world.add(inst);
  });

  /* ---------- 树模型 ---------- */
  const treePts = [];
  function tryAddTree(x, z, s = 1, y) {
    if (Math.abs(x) > PW / 2 - 1.2 || z < -PD / 2 + 1.2 || z > PD / 2 - 12) return;
    if (isOcc(x, z)) return;
    if (nearClearLandmark(x, z, -45)) return;
    if (inCampus(x, z, -0.5)) return;
    if (nearMetro(x, z, 0.75)) return;
    if (y === undefined && nearCurveRoad(x, z, 0.45)) return;
    for (const rl of xLines) if (Math.abs(x - rl.x) < rl.w / 2 + 0.25) return;
    for (const rl of zLines) if (Math.abs(z - rl.z) < rl.w / 2 + 0.25) return;
    const dxw = Math.abs(x - wcx) - whw, dzw = Math.abs(z - wcz) - whd;
    const moatHalf = moatOffU + moatW / 2;
    if ((Math.abs(dxw) < 0.78 || (dxw > 0 && dxw < moatHalf + 0.15)) && Math.abs(z - wcz) < whd + moatHalf) return;
    if ((Math.abs(dzw) < 0.78 || (dzw > 0 && dzw < moatHalf + 0.15)) && Math.abs(x - wcx) < whw + moatHalf) return;
    for (const pd of pondList) {
      if (((x - pd.x) / (pd.rx * 1.2)) ** 2 + ((z - pd.z) / (pd.rz * 1.2)) ** 2 < 1) return;
    }
    for (const p of PARKS) {
      if (p.lakeObj) {
        const le = ((x - p.lakeObj.x) / (p.lakeObj.rx * 1.08)) ** 2 + ((z - p.lakeObj.z) / (p.lakeObj.rz * 1.08)) ** 2;
        if (le < 1) return;
      }
    }
    treePts.push([x, z, s, y]);
  }

  PARKS.forEach((p) => {
    const n = Math.floor(p.rxU * p.rzU * 0.42);
    for (let i = 0; i < n; i++) {
      const a = rnd() * Math.PI * 2, r = Math.sqrt(rnd()) * 0.95;
      tryAddTree(p.x + Math.cos(a) * p.rxU * r, p.z + Math.sin(a) * p.rzU * r, rr(0.85, 1.45));
    }
  });
  for (let t = -whd - moatOffU; t <= whd + moatOffU; t += 1.45) {
    [0.92, moatOffU + 1.1, moatOffU + 1.85].forEach((off) => {
      tryAddTree(wcx - whw - off, wcz + t, rr(0.85, 1.25));
      tryAddTree(wcx + whw + off, wcz + t, rr(0.85, 1.25));
      tryAddTree(wcx + whw - off, wcz + t, rr(0.8, 1.1));
      tryAddTree(wcx - whw + off, wcz + t, rr(0.8, 1.1));
    });
  }
  for (let t = -whw - moatOffU; t <= whw + moatOffU; t += 1.45) {
    [0.92, moatOffU + 1.1, moatOffU + 1.85].forEach((off) => {
      tryAddTree(wcx + t, wcz - whd - off, rr(0.85, 1.25));
      tryAddTree(wcx + t, wcz + whd + off, rr(0.85, 1.25));
      tryAddTree(wcx + t, wcz + whd - off, rr(0.8, 1.1));
      tryAddTree(wcx + t, wcz - whd + off, rr(0.8, 1.1));
    });
  }
  xLines.filter((l) => l.w === wideRoadW).forEach(({ x, w }) => {
    for (let z = -PD / 2 + 8; z < PD / 2 - 15; z += 3.0) {
      [-1, 1].forEach((sgn) => tryAddTree(x + sgn * (w / 2 + 0.6), z + rr(-0.2, 0.2), rr(0.85, 1.15)));
    }
  });
  zLines.filter((l) => l.w === wideRoadW).forEach(({ z, w }) => {
    for (let x = -PW / 2 + 8; x < PW / 2 - 8; x += 3.0) {
      [-1, 1].forEach((sgn) => tryAddTree(x + rr(-0.2, 0.2), z + sgn * (w / 2 + 0.6), rr(0.85, 1.15)));
    }
  });
  // 庭院/楼间绿带成簇种树（代替原先满图随机撒点）
  courtyardTrees.forEach(([cx, cz]) => {
    [[0, 0], [0.62, 0.28], [-0.36, 0.58], [0.22, -0.62]].forEach(([ox, oz]) => {
      tryAddTree(cx + ox, cz + oz, rr(0.85, 1.2));
    });
  });
  for (let z = bzTop + 1.5; z < bzBot - 1.5; z += 2.0) {
    tryAddTree(bhcAxisX - 2.3, z, 1.05);
    tryAddTree(bhcAxisX + 2.3, z, 1.05);
  }
  // 城外坡地上的散树：地势一起来，坡面就得有林子，否则只是光溜溜的绿馒头
  for (let i = 0; i < 1100; i++) {
    const x = rr(-PW / 2 + 1.2, PW / 2 - 1.2);
    const z = rr(-PD / 2 + 1.5, PD / 2 - 12.5);
    if (Math.abs(x) < coreX - 1.2 && z > coreZN - 1.2 && z < coreZS + 1.2) continue;
    const h = terrainH(x, z);
    if (h < 0.3) continue;
    if (rnd() > 0.32 + Math.min(0.55, h / 6)) continue;
    treePts.push([x, z, rr(0.85, 1.4), groundY(x, z) - 0.02]);
  }

  /* ---------- 地形起伏：公园里的缓丘与草坡 ---------- */
  const moundMat = makeMat({ day: 0x9ec47b, night: 0x253f39 }, { rough: 1 });
  function mound(x, z, r, h, squash = 0.86) {
    const geo = new THREE.SphereGeometry(1, 20, 12, 0, Math.PI * 2, 0, Math.PI / 2);
    const m = new THREE.Mesh(geo, moundMat);
    m.scale.set(r, h, r * squash);
    m.position.set(x, 0.02, z);
    m.castShadow = true; m.receiveShadow = true;
    world.add(m);
    return { x, z, r, h, sq: squash };
  }
  function moundTopY(md, dx, dz) {
    const q = 1 - ((dx / md.r) ** 2 + (dz / (md.r * md.sq)) ** 2);
    return q > 0 ? 0.02 + md.h * Math.sqrt(q) : 0.02;
  }
  const parkMounds = [];
  PARKS.forEach((p, i) => {
    const n = 2 + (i % 2);
    for (let k = 0; k < n; k++) {
      const a = rnd() * Math.PI * 2, rr0 = Math.sqrt(rnd()) * 0.6;
      const mx = p.x + Math.cos(a) * p.rxU * rr0, mz = p.z + Math.sin(a) * p.rzU * rr0;
      if (p.lakeObj && Math.hypot(mx - p.lakeObj.x, mz - p.lakeObj.z) < p.lakeObj.rx + 2.2) continue;
      const md = mound(mx, mz, rr(1.8, 3.6), rr(0.35, 0.85), rr(0.78, 1.0));
      parkMounds.push(md);
      // 丘上点缀几棵树，草坡才不空
      for (let t = 0; t < 5; t++) {
        const ta = rnd() * Math.PI * 2, tr = Math.sqrt(rnd()) * 0.72;
        const tx = md.x + Math.cos(ta) * md.r * tr, tz = md.z + Math.sin(ta) * md.r * md.sq * tr;
        const ty = moundTopY(md, tx - md.x, tz - md.z);
        if (ty > 0.12) treePts.push([tx, tz, rr(0.7, 1.0), ty - 0.02]);
      }
    }
  });
  // 绿地街区里的缓丘：草地上有起伏，比一块平板更像地形
  greenMoundSpots.forEach((g) => {
    const md = mound(g.x, g.z, g.r, g.h, rr(0.78, 1.0));
    for (let t = 0; t < 4; t++) {
      const ta = rnd() * Math.PI * 2, tr = Math.sqrt(rnd()) * 0.65;
      const tx = md.x + Math.cos(ta) * md.r * tr, tz = md.z + Math.sin(ta) * md.r * md.sq * tr;
      treePts.push([tx, tz, rr(0.65, 0.9), moundTopY(md, tx - md.x, tz - md.z) - 0.02]);
    }
  });
  // 山脚绿坡已由地形网格自己抬起来，这里只补坡上的树，不再单独立小丘

  /* ---------- 秦岭：多层山脊，顶点着色（山脚草绿→山腰林绿→山顶岩灰） ---------- */
  const C_LOW = new THREE.Color(0x9ac276);
  const C_MID = new THREE.Color(0x6c9c66);
  const C_ROCK = new THREE.Color(0xb6bfb3);
  const ridgeMats = [];
  function ridgeMat(nightHex) {
    const m = new THREE.MeshStandardMaterial({
      vertexColors: true, roughness: 1, metalness: 0, side: THREE.DoubleSide,
    });
    registry.push({ m, day: 0xffffff, night: nightHex });
    ridgeMats.push(m);
    return m;
  }
  const hillNearM = ridgeMat(0x2b3b3c);
  const hillMidM = ridgeMat(0x263545);
  const hillFarM = ridgeMat(0x223040);

  function buildRidge(zBase, depth, minH, maxH, mat, seed, opts = {}) {
    const r2 = mulberry32(seed);
    const segs = opts.segs || 150;
    const peaks = [];
    for (let p = 0; p < (opts.peaks || 24); p++) {
      peaks.push({ t: 0.01 + r2() * 0.98, h: 0.32 + r2() * 0.68, w: 0.02 + r2() * 0.055 });
    }
    const xs = [], hs = [], zo = [];
    for (let i = 0; i <= segs; i++) {
      const t = i / segs;
      xs.push(-PW / 2 - 1.5 + t * (PW + 3));
      let prof = 0.02;
      for (const p of peaks) {
        const d = Math.abs(t - p.t) / p.w;
        if (d < 1) prof = Math.max(prof, p.h * Math.pow(1 - d, 1.65));
      }
      // 两个八度的细起伏，山脊线不再是一条规律折线
      prof += 0.05 * Math.sin(t * 29 + seed) + 0.03 * Math.sin(t * 71 + seed * 2.1) + 0.02 * Math.sin(t * 139 + seed * 0.7);
      prof = Math.max(0.015, Math.min(prof, 1.15));
      const edgeFade = Math.pow(Math.sin(Math.min(Math.max(t, 0.001), 0.999) * Math.PI), 0.3);
      hs.push((minH + (maxH - minH) * prof) * (0.26 + 0.74 * edgeFade));
      zo.push((r2() - 0.5) * depth * 0.34);
    }
    const pos = [], col = [];
    const cTmp = new THREE.Color();
    const pushV = (x, y, z) => {
      pos.push(x, y, z);
      const k = Math.min(Math.max(y / (maxH || 1), 0), 1);
      if (k < 0.55) cTmp.copy(opts.low || C_LOW).lerp(opts.mid || C_MID, k / 0.55);
      else cTmp.copy(opts.mid || C_MID).lerp(opts.rock || C_ROCK, (k - 0.55) / 0.45);
      const d = (r2() - 0.5) * 0.075;      // 每点轻微色差，远看有岩石/植被斑驳
      col.push(cTmp.r + d, cTmp.g + d * 0.9, cTmp.b + d * 0.65);
    };
    for (let i = 0; i < segs; i++) {
      const x0 = xs[i], x1 = xs[i + 1], h0 = hs[i], h1 = hs[i + 1];
      const zb0 = zBase + zo[i], zb1 = zBase + zo[i + 1];
      const zc0 = zBase - depth * 0.45 + zo[i] * 0.55, zc1 = zBase - depth * 0.45 + zo[i + 1] * 0.55;
      const zf0 = zBase - depth, zf1 = zBase - depth;
      pushV(x0, 0, zb0); pushV(x1, 0, zb1); pushV(x0, h0, zc0);
      pushV(x1, 0, zb1); pushV(x1, h1, zc1); pushV(x0, h0, zc0);
      pushV(x0, h0, zc0); pushV(x1, h1, zc1); pushV(x0, 0, zf0);
      pushV(x1, h1, zc1); pushV(x1, 0, zf1); pushV(x0, 0, zf0);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    geo.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
    geo.computeVertexNormals();
    const mesh = new THREE.Mesh(geo, mat);
    mesh.castShadow = opts.shadow !== false;
    mesh.receiveShadow = true;
    world.add(mesh);
    // 山脊线上的树：沿脊散布成林，远看山不再是一条光面条带
    const step = opts.treeStep || 0;
    if (step > 0) {
      const tr = mulberry32(seed + 91);
      for (let i = 2; i < segs - 2; i += 1) {
        if (tr() > step) continue;
        const y = hs[i], zc = zBase - depth * 0.45 + zo[i] * 0.55;
        treePts.push([xs[i] + (tr() - 0.5) * 0.8, zc + (tr() - 0.5) * 0.8, 0.8 + tr() * 0.5, y * 0.99]);
      }
    }
    return { mesh, xs, hs, zo, zBase, depth };
  }

  buildRidge(PD / 2 - 2.4, 4.8, 1.6, 4.2, hillNearM, 19, { segs: 160, peaks: 30, treeStep: 0.5, low: new THREE.Color(0xa8ca7f) });
  buildRidge(PD / 2 - 6.4, 5.2, 4.0, 10.0, hillMidM, 7, { segs: 160, peaks: 26, treeStep: 0.42 });
  buildRidge(PD / 2 - 10.0, 5.2, 8.5, 23.0, hillFarM, 5, {
    segs: 150, peaks: 22, treeStep: 0.2,
    low: new THREE.Color(0x9ab2b0), mid: new THREE.Color(0x7e97a4), rock: new THREE.Color(0xb7c6cb),
  });

  const trunkGeo = new THREE.CylinderGeometry(0.05, 0.085, 0.45, 5);
  trunkGeo.translate(0, 0.225, 0);
  const crownGeo = new THREE.IcosahedronGeometry(0.40, 1);
  crownGeo.scale(1, 1.12, 1);
  crownGeo.translate(0, 0.68, 0);
  const trunkMat = makeMat({ day: 0x8d6e4e, night: 0x3a3028 });
  const crownMat = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.95, flatShading: true });
  registry.push({ m: crownMat, day: 0xffffff, night: 0x365645, nightEm: null, nightEi: 0 });
  const trunkInst = new THREE.InstancedMesh(trunkGeo, trunkMat, treePts.length);
  const crownInst = new THREE.InstancedMesh(crownGeo, crownMat, treePts.length);
  const greens = [new THREE.Color(0x6fa35c), new THREE.Color(0x7fb468), new THREE.Color(0x5f9650), new THREE.Color(0x8cbe76)];
  treePts.forEach(([x, z, s, ty], i) => {
    vPos.set(x, ty !== undefined ? ty : groundY(x, z) - 0.02, z);
    vScl.set(s, s * rr(0.92, 1.15), s);
    m4.compose(vPos, qId, vScl);
    trunkInst.setMatrixAt(i, m4);
    crownInst.setMatrixAt(i, m4);
    crownInst.setColorAt(i, greens[i % greens.length]);
  });
  trunkInst.instanceMatrix.needsUpdate = true;
  crownInst.instanceMatrix.needsUpdate = true;
  if (crownInst.instanceColor) crownInst.instanceColor.needsUpdate = true;
  crownInst.castShadow = true;
  crownInst.receiveShadow = true;
  world.add(trunkInst);
  world.add(crownInst);

  const lanternInst = new THREE.InstancedMesh(lanternGeo, lanternMat, lanternSpots.length);
  const poleMat = makeMat(C.wood);
  lanternSpots.forEach(([x, z], i) => {
    vPos.set(x, 0.85, z); vScl.set(1, 1, 1);
    m4.compose(vPos, qId, vScl);
    lanternInst.setMatrixAt(i, m4);
    const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.025, 0.025, 0.8, 5), poleMat);
    pole.position.set(x, 0.45, z);
    world.add(pole);
  });
  world.add(lanternInst);

  /* 秦岭山脊已在上方与树林一起生成（多层 + 顶点着色） */

  /* ---------- 地标 ---------- */
  const objs = [];
  const pickables = [];

  function placeModel(id, wrap, opt = {}) {
    const [la, lo] = GEO[id] || [34.26, 108.945];
    const [x, z] = project(la, lo);
    if (opt.rotY) wrap.rotation.y = opt.rotY;
    wrap.updateMatrixWorld(true);
    const bb0 = new THREE.Box3().setFromObject(wrap);
    const sz0 = bb0.getSize(new THREE.Vector3());
    const pad = opt.pad !== undefined ? opt.pad : 1.6;
    const podW = sz0.x + pad * 2, podD = sz0.z + pad * 2;
    const podH = 0.16;

    const pod = new THREE.Mesh(new THREE.BoxGeometry(podW, podH, podD), plazaMat);
    pod.position.set(x, podH / 2 + 0.12, z);
    pod.receiveShadow = true;
    world.add(pod);

    wrap.position.set(x, podH + 0.12, z);
    wrap.userData.id = id;
    wrap.userData.pickable = true;
    world.add(wrap);
    pickables.push(wrap);

    addEdgeStrips(wrap, edgeLineMat);
    addGroundHalo(world, x, z, podW + 0.7, podD + 0.7, 0.15, stripMat);

    const blob = new THREE.Mesh(
      new THREE.PlaneGeometry(podW * 1.3, podD * 1.3),
      new THREE.MeshBasicMaterial({ map: getBlobTexture(), transparent: true, depthWrite: false, opacity: 0.65 }),
    );
    blob.rotation.x = -Math.PI / 2;
    blob.position.set(x, podH + 0.135, z);
    blob.renderOrder = 2;
    world.add(blob);

    wrap.updateMatrixWorld(true);
    const bb = new THREE.Box3().setFromObject(wrap);
    objs.push({
      id, group: wrap, x, z,
      simple: opt.simple === true, campus: opt.campus === true,
      topY: bb.max.y,
      r: Math.max(bb.max.y - podH, 2),
      footR: Math.max(podW, podD) * 0.5,
    });
    return wrap;
  }

  const legacySpec = {
    zhonglou: { w: 36,  h: 36,   icon: 8.0, hx: 10.0 },
    shxbm:    { w: 110, d: 70, h: 22, icon: 5.2, hx: 8.0 },
    dayanta:  { w: 26,  h: 64.5, icon: 5.2, hx: 6.2 },
    bhc:      { w: 190, d: 40, h: 16, icon: 3.8, hx: 7.5 },
    mixc:     { w: 170, d: 130, h: 42, icon: 2.9, hx: 5.5 },
  };
  const legacyBuilders = {
    zhonglou: buildZhonglou, shxbm: buildShaanxiMuseum, dayanta: buildDayanta,
    bhc: buildTangMall, mixc: buildMixc,
  };
  LANDMARKS.forEach((d) => {
    const b = legacyBuilders[d.id];
    if (!b) return;
    const spec = legacySpec[d.id] || { w: 60, h: 30, icon: 4, hx: 5 };
    const wrap = adoptModel(b(), spec.w * spec.icon, spec.h, {
      dMeters: (spec.d || spec.w) * spec.icon,
      hExag: spec.hx,
    });
    placeModel(d.id, wrap, { rotY: d.id === 'bhc' ? Math.PI / 2 : 0, pad: d.id === 'zhonglou' ? 2.2 : 1.5 });
  });

  const simpleSpec = {
    gulou:      { m: () => buildGulou(makeMat, C),       icon: 6.4, hx: 5.4 },
    shuyuanmen: { m: () => buildShuyuanmen(makeMat, C),  icon: 3.8, hx: 6.0 },
    guangrensi: { m: () => buildGuangrensi(makeMat, C),  icon: 3.8, hx: 6.0 },
    xiaoyanta:  { m: () => buildXiaoyanta(makeMat, C),   icon: 5.2, hx: 6.2 },
    chenghuang: { m: () => buildChenghuang(makeMat, C),  icon: 3.8, hx: 6.0 },
    qingzhensi: { m: () => buildQingzhensi(makeMat, C),  icon: 3.8, hx: 6.0 },
    xb:         { m: () => buildNorthStation(makeMat, C), icon: 7.0, hx: 5.5 },
    rail:       { m: () => buildRailStation(makeMat, C),  icon: 6.0, hx: 5.8 },
    airport:    { m: () => buildAirport(makeMat, C),      icon: 7.0, hx: 5.8 },
    yongningmen:{ m: () => buildYongningmen(makeMat, C),  icon: 6.5, hx: 5.5 },
    daminggong: { m: () => buildDaminggong(makeMat, C),    icon: 6.0, hx: 4.5 },
    furongyuan: { m: () => buildFurongyuan(makeMat, C),   icon: 6.5, hx: 4.5 },
    yongxingfang:{ m: () => buildYongxingfang(makeMat, C), icon: 5.5, hx: 4.5 },
    xingshansi: { m: () => buildXingshansi(makeMat, C),   icon: 4.5, hx: 5.0 },
    qinglongsi: { m: () => buildQinglongsi(makeMat, C),    icon: 4.5, hx: 5.5 },
    xingqinggong:{ m: () => buildXingqinggong(makeMat, C), icon: 6.5, hx: 4.5 },
    qujiangchi: { m: () => buildQujiangchi(makeMat, C),   icon: 7.0, hx: 3.5 },
    huiminjie:  { m: () => buildHuiminjie(makeMat, C),    icon: 5.5, hx: 4.5 },
    bingmayong: { m: () => buildBingmayong(makeMat, C),    icon: 6.0, hx: 3.0 },
    huaqingchi: { m: () => buildHuaqingchi(makeMat, C),   icon: 6.0, hx: 5.0 },
  };
  Object.entries(simpleSpec).forEach(([id, s]) => {
    const g = s.m();
    bakeTransforms(g);
    bakeScale(g, s.icon / U, s.hx / U, s.icon / U);
    const bb = new THREE.Box3().setFromObject(g);
    const c = bb.getCenter(new THREE.Vector3());
    g.position.set(-c.x, -bb.min.y, -c.z);
    const wrap = new THREE.Group();
    wrap.add(g);
    placeModel(id, wrap, { simple: true, pad: 1.3 });
  });

  // 电视塔（万象城旁装饰）
  const tvWrap = new THREE.Group();
  tvWrap.add(buildTvTower(makeMat, C));
  {
    const [tx, tz] = project(GEO.tv[0], GEO.tv[1]);
    tvWrap.position.set(tx, 0.05, tz);
    world.add(tvWrap);
    addEdgeStrips(tvWrap, edgeLineMat);
  }

  // 西北大学长安校区
  placeModel('nwu', buildCampus(makeMat, C), { simple: true, campus: true, pad: 0.9 });
  {
    const campusTrees = [];
    for (let x = -10; x <= 10; x += 1.6) {
      if (Math.abs(x - (-2.5)) < 1.4 || (x > 3.4 && x < 11.2)) continue;
      campusTrees.push([x, -7.2], [x, 7.2]);
    }
    [-11.2, 11.2].forEach((x) => {
      for (let z = -5.5; z <= 5.5; z += 1.8) campusTrees.push([x, z]);
    });
    const cTreeMat = makeMat({ day: 0x7ea868, night: 0x365645 });
    campusTrees.forEach(([dx, dz]) => {
      const tr = new THREE.Mesh(trunkGeo, trunkMat);
      const cr = new THREE.Mesh(crownGeo, cTreeMat);
      tr.position.set(nwuX + dx, 0.18, nwuZ + dz);
      cr.position.set(nwuX + dx, 0.18, nwuZ + dz);
      tr.scale.setScalar(1.15); cr.scale.setScalar(1.15);
      world.add(tr); world.add(cr);
    });
  }

  /* ---------- 标签 ---------- */
  const labelEls = new Map();
  if (labelsBox) {
    const HUB = ['xb', 'rail', 'airport'];
    const all = [
      ...LANDMARKS.map((d) => ({ id: d.id, name: d.name, simple: false, cat: 'main' })),
      ...EXTRA_SPOTS.map((d) => ({
        id: d.id, name: d.campus ? '西北大学 · 长安校区' : d.name,
        simple: true, campus: !!d.campus, hub: HUB.includes(d.id),
        cat: d.campus ? 'campus' : (HUB.includes(d.id) ? 'hub' : 'site'),
      })),
    ];
    all.forEach((d) => {
      const el = document.createElement('div');
      el.className = 'lbl ' + d.cat;
      el.textContent = d.name;
      el.onclick = () => select(d.id);
      labelsBox.appendChild(el);
      labelEls.set(d.id, el);
    });
  }

  /* ---------- 交互 ---------- */
  const ray = new THREE.Raycaster();
  const mouse = new THREE.Vector2();
  let hovered = null, active = null;
  const api = { onSelect: null, onHover: null };

  function pickAt(cx, cy) {
    mouse.set((cx / W()) * 2 - 1, -((cy / H()) * 2 - 1));
    ray.setFromCamera(mouse, camera);
    const hits = ray.intersectObjects(pickables, true);
    if (!hits.length) return null;
    let p = hits[0].object;
    while (p && !p.userData.id) p = p.parent;
    return p ? p.userData.id : null;
  }
  function select(id) {
    if (!id) return;
    active = id;
    focus(id);
    if (api.onSelect) api.onSelect(id);
  }
  canvas.addEventListener('pointermove', (ev) => {
    const prev = hovered;
    hovered = pickAt(ev.clientX, ev.clientY);
    canvas.style.cursor = hovered ? 'pointer' : 'grab';
    if (hovered !== prev && api.onHover) api.onHover(hovered);
  });
  canvas.addEventListener('click', (ev) => {
    const id = pickAt(ev.clientX, ev.clientY);
    if (id) select(id);
  });

  /* ---------- 镜头推进 ---------- */
  let tween = null;
  function focus(id) {
    const o = objs.find((q) => q.id === id);
    if (!o) return;
    controls.autoRotate = false;
    let tx = o.x, tz = o.z;
    // 万象城聚焦时把旁边的西部之光电视塔一起框进来
    if (id === 'mixc') {
      const [tvX, tvZ] = project(GEO.tv[0], GEO.tv[1]);
      tx = (o.x + tvX) * 0.5;
      tz = (o.z + tvZ) * 0.5 - 1.0;
    }
    const tgt = new THREE.Vector3(tx, Math.min(o.topY * 0.42, 5.5), tz);
    const dir = new THREE.Vector3(0.24, 0.66, 1.0).normalize();
    const dist = Math.max(25, Math.max(o.r * 3.0, o.footR * 3.8)) * (id === 'mixc' ? 1.55 : 1);
    tween = {
      t0: performance.now(), dur: 820,
      cam0: camera.position.clone(), cam1: tgt.clone().add(dir.multiplyScalar(dist)),
      tgt0: controls.target.clone(), tgt1: tgt,
    };
  }
  function resetView() {
    controls.autoRotate = false; active = null; userMoved = false;
    tween = {
      t0: performance.now(), dur: 900,
      cam0: camera.position.clone(), cam1: HOME_POS.clone(),
      tgt0: controls.target.clone(), tgt1: HOME_TGT.clone(),
    };
  }
  function stepTween(now) {
    if (!tween) return;
    const k = Math.min((now - tween.t0) / tween.dur, 1);
    const e = 1 - Math.pow(1 - k, 3);
    camera.position.lerpVectors(tween.cam0, tween.cam1, e);
    controls.target.lerpVectors(tween.tgt0, tween.tgt1, e);
    if (k >= 1) tween = null;
  }

  /* ---------- 昼夜与天气：一天里的光线、云、雨雪 ---------- */
  const SKY_KEYS = [
    [0.0, 0x080f1c], [4.6, 0x121d31], [5.8, 0x2e3a55], [6.6, 0x8b6c74],
    [7.4, 0xd8a887], [8.6, 0xcadfe8], [12, 0xdbe9ef], [16, 0xd6e4ec],
    [17.4, 0xe4b58c], [18.8, 0x7a6076], [19.8, 0x2a3550], [21, 0x101a2c], [24, 0x080f1c],
  ];
  const cSky = new THREE.Color(), cA = new THREE.Color(), cB = new THREE.Color();
  function skyAt(t) {
    let i = 0;
    while (i < SKY_KEYS.length - 2 && t > SKY_KEYS[i + 1][0]) i++;
    const a = SKY_KEYS[i], b = SKY_KEYS[i + 1];
    const k = Math.min(1, Math.max(0, (t - a[0]) / Math.max(0.001, b[0] - a[0])));
    return cSky.setHex(a[1]).lerp(cA.setHex(b[1]), k);
  }

  let curMode = 'day';
  let tod = 10.5;            // 0-24 小时
  let autoTime = false;      // 时间自动流动
  let nightK = 0;            // 0 白天 → 1 夜
  let wx = null;             // 当前天气档位（weather.js 的 PRESETS 之一）

  /* 降水粒子：雨是细长雨丝，雪是慢飘的白片 */
  function makeSpriteTex(w, h, draw) {
    const cv = document.createElement('canvas');
    cv.width = w; cv.height = h;
    draw(cv.getContext('2d'), w, h);
    const t = new THREE.CanvasTexture(cv);
    t.needsUpdate = true;
    return t;
  }
  const streakTex = makeSpriteTex(16, 64, (g, w, h) => {
    const grd = g.createLinearGradient(0, 0, 0, h);
    grd.addColorStop(0.0, 'rgba(255,255,255,0)');
    grd.addColorStop(0.22, 'rgba(255,255,255,0.75)');
    grd.addColorStop(0.82, 'rgba(255,255,255,0.95)');
    grd.addColorStop(1.0, 'rgba(255,255,255,0)');
    g.fillStyle = grd;
    g.fillRect(w * 0.40, 0, w * 0.20, h);
  });
  const flakeTex = makeSpriteTex(64, 64, (g, w) => {
    const grd = g.createRadialGradient(w / 2, w / 2, 0, w / 2, w / 2, w / 2);
    grd.addColorStop(0, 'rgba(255,255,255,1)');
    grd.addColorStop(0.5, 'rgba(255,255,255,0.8)');
    grd.addColorStop(1, 'rgba(255,255,255,0)');
    g.fillStyle = grd;
    g.fillRect(0, 0, w, w);
  });

  const PRECIP_N = 4200;
  const precipGeo = new THREE.BufferGeometry();
  const pPos = new Float32Array(PRECIP_N * 3);
  const pSpd = new Float32Array(PRECIP_N);
  for (let i = 0; i < PRECIP_N; i++) {
    pPos[i * 3] = (rnd() - 0.5) * (PW + 30);
    pPos[i * 3 + 1] = rnd() * 95;
    pPos[i * 3 + 2] = (rnd() - 0.5) * (PD + 30);
    pSpd[i] = 0.55 + rnd() * 0.9;
  }
  precipGeo.setAttribute('position', new THREE.BufferAttribute(pPos, 3));
  const precipMat = new THREE.PointsMaterial({
    color: 0xbcd6ec, size: 0.5, transparent: true, opacity: 0, depthWrite: false,
    sizeAttenuation: true, map: streakTex, alphaTest: 0.02, fog: false,
  });
  const precip = new THREE.Points(precipGeo, precipMat);
  precip.frustumCulled = false;
  scene.add(precip);

  let ambBase = 0.16, hemiBase = 0.56, sunBase = 1.85;
  let skyClock = 0, flash = 0;
  const cC = new THREE.Color(), cD = new THREE.Color();

  function applyScene() {
    const ang = ((tod - 6) / 12) * Math.PI;       // 6:00 → 0，12:00 → π/2，18:00 → π
    const alt = Math.sin(ang);
    nightK = 1 - Math.min(1, Math.max(0, (alt + 0.14) / 0.34));
    curMode = nightK > 0.5 ? 'night' : 'day';
    const cloud = wx ? wx.cloud : 0.2;
    const dim = wx ? wx.dim : 1;
    const sat = wx ? wx.sat : 1;
    const rainAmt = wx ? wx.rain : 0;
    const snowAmt = wx ? wx.snow : 0;

    // 天色：地平线（时刻色） → 云量灰化 → 亮度 → 天气降饱和
    skyAt(tod);
    cSky.lerp(cA.setHex(0x9aa6ad), cloud * 0.5);
    const bright = (0.46 + 0.54 * Math.max(0, alt)) * (0.74 + 0.26 * dim);
    cSky.multiplyScalar(bright);
    if (sat < 1) {
      const lum = cSky.r * 0.3 + cSky.g * 0.6 + cSky.b * 0.1;
      cSky.lerp(cA.setRGB(lum, lum, lum), (1 - sat) * 0.75);
    }
    scene.background.copy(cSky);

    // 天顶：白天偏蓝，低太阳偏紫，夜里深藏青，云多时压成灰
    cD.setHex(0x2f6cb4).lerp(cC.setHex(0x4b3f6e), 1 - Math.min(1, Math.max(0, alt) * 2.4));
    cD.lerp(cC.setHex(0x0a1426), nightK);
    cD.lerp(cC.setHex(0x8b959d), cloud * (1 - nightK) * 0.6);
    if (sat < 1) {
      const lz = cD.r * 0.3 + cD.g * 0.6 + cD.b * 0.1;
      cD.lerp(cC.setRGB(lz, lz, lz), (1 - sat) * 0.7);
    }
    skyUni.uZenith.value.copy(cD);
    skyUni.uHorizon.value.copy(cSky);
    skyUni.uGround.value.copy(cSky).lerp(cC.setHex(0x8a8477), 0.55).multiplyScalar(0.92);
    skyUni.uCloud.value = cloud;
    skyUni.uNight.value = nightK;
    skyUni.uStars.value = nightK * (1 - Math.min(1, cloud * 1.15)) * 0.8;
    skyUni.uHaze.value = wx ? Math.min(0.9, wx.fogAmt * 1.25) : 0.05;
    if (wx && wx.fogTint) skyUni.uHazeCol.value.setHex(wx.fogTint).lerp(cSky, 0.5);
    else skyUni.uHazeCol.value.copy(cSky).lerp(cC.setHex(0xffffff), 0.3);

    // 雾：天色一脉相承，按天气档位收放；霾天带一点土黄
    scene.fog.color.copy(cSky);
    if (wx && wx.fogTint) scene.fog.color.lerp(cA.setHex(wx.fogTint), wx.fogTintAmt || 0.3);
    const fn = wx ? wx.fogNear : 110, ff = wx ? wx.fogFar : 235;
    scene.fog.near = 600 * (fn / 110);
    scene.fog.far = 1500 * (ff / 235);

    // 太阳 / 月亮方向：沿一天转一圈，低角度时长影子
    const R = 430;
    const el = Math.max(0.16, alt);
    sun.position.set(Math.cos(ang) * R * 0.72, el * R, Math.sin(ang) * R * 0.5 + PD * 0.18);

    const sunny = 1 - cloud * 0.7;
    const dayK = Math.max(0, alt) * (1 - nightK);
    sunBase = (0.24 + 2.1 * dayK * sunny + 0.5 * nightK) * (0.62 + 0.38 * (1 - rainAmt));
    sun.intensity = sunBase;
    sun.color.copy(cA.setHex(0xfff1d6)).lerp(cB.setHex(0xa9c2ff), nightK);
    if (!nightK && dayK < 0.35) sun.color.lerp(cB.setHex(0xffb27a), 1 - dayK / 0.35);

    // 天空里的日轮 / 月轮：方向跟着太阳走，云厚了就被挡住
    skyUni.uSunDir.value.copy(sun.position).normalize();
    if (nightK > 0.5) skyUni.uSunColor.value.setHex(0xdfe9ff).multiplyScalar(0.85);
    else skyUni.uSunColor.value.copy(sun.color);
    skyUni.uSunAmt.value = (1 - Math.min(0.94, cloud * 0.92)) * (nightK > 0.5 ? 0.7 : 1.0);
    skyUni.uCloudCol.value.setHex(0xffffff).lerp(cA.setHex(0x9aa3ac), cloud * 0.55)
      .multiplyScalar(0.5 + 0.5 * (1 - nightK));
    skyUni.uCloudDark.value.setHex(0x6b747f).lerp(cA.setHex(0x1a2230), nightK);

    hemiBase = 0.3 + 0.34 * Math.max(0, alt) * (1 - nightK) + 0.3 * nightK;
    hemi.intensity = hemiBase;
    hemi.color.copy(cA.setHex(0xfffdf8)).lerp(cB.setHex(0xa9c4f2), nightK);
    hemi.groundColor.copy(cA.setHex(0xcfc3a8)).lerp(cB.setHex(0x2b3a4a), nightK);
    amb.color.copy(cA.setHex(0xffffff)).lerp(cB.setHex(0xffdcb0), nightK);
    ambBase = 0.12 + 0.4 * nightK;
    amb.intensity = ambBase;
    renderer.toneMappingExposure = 1.0 + 0.34 * nightK + (wx ? (wx.exp - 1) * 0.6 : 0);
    deskMat.color.copy(cA.setHex(0xf4efe4)).lerp(cB.setHex(0x0d1520), nightK);

    // 材质统一从 day 色过渡到 night 色（含灯光发光强度）
    registry.forEach((e) => {
      e.m.color.copy(cA.setHex(e.day)).lerp(cB.setHex(e.night), nightK);
      if (e.m === stripMat) {
        e.m.emissive.setHex(nightK > 0.4 ? 0xffc76b : 0xffcf80);
        e.m.emissiveIntensity = 0.16 + 2.04 * nightK;
      } else {
        e.m.emissive.setHex(e.nightEm || 0x0e1624);
        e.m.emissiveIntensity = nightK * (e.nightEi || (e.nightEm ? 1.0 : 0.5));
      }
    });

    roofStripMat.color.copy(cA.setHex(0xdcb55e)).lerp(cB.setHex(0xffcf80), nightK);
    roofStripMat.emissive.setHex(0xffc76b);
    roofStripMat.emissiveIntensity = 0.12 + 1.78 * nightK;

    edgeLineMat.opacity = 0.42 + 0.53 * nightK;
    metroMats.forEach((m) => { m.emissiveIntensity = 0.22 + 0.73 * nightK; });

    // 天气落到地表：雨天路面变深变亮（湿地反光），雪天铺一层白，霾天连地面都发灰
    roadMat.roughness = 0.96 - 0.58 * rainAmt;
    roadMat.metalness = 0.18 * rainAmt;
    if (rainAmt > 0.02) roadMat.color.multiplyScalar(1 - 0.18 * rainAmt);
    if (snowAmt > 0.02) {
      padMat.color.lerp(cA.setHex(0xf4f7f9), snowAmt * 0.34);
      grassMat.color.lerp(cA.setHex(0xe2ecee), snowAmt * 0.3);
      plateTopMat.color.lerp(cA.setHex(0xeef2f4), snowAmt * 0.22);
      roadMat.color.lerp(cA.setHex(0xdfe7ec), snowAmt * 0.28);
      roadMat.roughness = 0.9;
    }

    // 降水：雨丝 / 雪花，强度和风一起变
    const amt = Math.max(rainAmt, snowAmt);
    const wet = amt > 0.02;
    precip.visible = wet;
    if (wet) {
      const isSnow = snowAmt > rainAmt;
      const want = isSnow ? flakeTex : streakTex;
      if (precipMat.map !== want) {
        precipMat.map = want;
        precipMat.needsUpdate = true;
      }
      precipMat.size = isSnow ? 1.45 : 2.3;
      precipMat.opacity = Math.min(0.9, 0.2 + amt * 0.8);
      precipMat.color.setHex(isSnow ? 0xffffff : 0xc9dcf2);
      precipGeo.setDrawRange(0, Math.max(160, Math.floor(PRECIP_N * (0.16 + amt * 0.84))));
    }
  }

  let lastTick = 0;
  function stepWeather(now) {
    const dt = lastTick ? Math.min(0.06, (now - lastTick) / 1000) : 0;
    lastTick = now;
    const wind = wx ? wx.wind : 0.25;

    // 云一直在走，风越大走得越快
    skyClock += dt * (0.5 + wind * 1.6);
    skyUni.uTime.value = skyClock;

    // 雷阵雨：偶发闪电，天先亮一下再暗回去
    if (wx && wx.rain > 0.85 && dt > 0 && flash < 0.02 && rnd() < dt * 0.16) flash = 1;
    if (flash > 0.01) {
      flash *= Math.pow(0.015, dt);
      skyUni.uFlash.value = flash * 0.6;
      amb.intensity = ambBase + flash * 1.6;
      hemi.intensity = hemiBase + flash * 0.9;
      sun.intensity = sunBase + flash * 1.3;
    } else if (skyUni.uFlash.value !== 0) {
      flash = 0;
      skyUni.uFlash.value = 0;
      amb.intensity = ambBase;
      hemi.intensity = hemiBase;
      sun.intensity = sunBase;
    }

    if (autoTime) {
      tod = (tod + dt * 0.1) % 24;
      applyScene();
    }
    if (!precip.visible) return;
    const snow = wx && wx.snow > wx.rain;
    const pos = precipGeo.attributes.position;
    const fall = snow ? 7 : 52;
    const drift = (snow ? 2.4 : 1.2) * wind;
    for (let i = 0; i < PRECIP_N; i++) {
      let y = pos.array[i * 3 + 1] - fall * pSpd[i] * dt;
      if (y < 0) {
        y = 92 + rnd() * 4;
        pos.array[i * 3] = (rnd() - 0.5) * (PW + 30);
        pos.array[i * 3 + 2] = (rnd() - 0.5) * (PD + 30);
      }
      if (snow) {
        pos.array[i * 3] += Math.sin(now / 900 + i) * 0.02 + drift * dt;
        pos.array[i * 3 + 2] += Math.cos(now / 1100 + i) * 0.012;
      }
      pos.array[i * 3 + 1] = y;
    }
    pos.needsUpdate = true;
  }

  function setMode(next) {
    curMode = next === 'night' ? 'night' : 'day';
    tod = curMode === 'night' ? 21.2 : 10.5;
    applyScene();
  }
  function setTime(h) {
    tod = ((Number(h) % 24) + 24) % 24;
    autoTime = false;
    curMode = (tod < 6.2 || tod > 19.4) ? 'night' : 'day';
    applyScene();
  }
  function setAutoTime(on) { autoTime = !!on; }
  function setWeather(preset) { wx = preset || null; applyScene(); }

  /* ---------- 主循环 ---------- */
  const tmpV = new THREE.Vector3();
  function tick(now) {
    stepTween(now);
    stepWeather(now);
    objs.forEach((o) => {
      const lts = o.group.userData.lanterns;
      if (lts && lts.length) {
        lts.forEach((l, i) => {
          if (l.material) l.material.emissiveIntensity = nightK > 0.45
            ? 1.0 + Math.sin(now / 460 + i) * 0.35 : 0.25;
        });
      }
    });

    if (labelEls.size) {
      const placed = [];
      const ordered = [...objs].sort((a, b) => {
        if (active) {
          if (a.id === active) return -1;
          if (b.id === active) return 1;
        }
        if (a.simple !== b.simple) return a.simple ? 1 : -1;
        return 0;
      });
      ordered.forEach((o) => {
        const el = labelEls.get(o.id);
        if (!el) return;
        // 选中聚焦某个景点时，只显示它自己的标签，避免后方建筑的标签落在这栋楼屋顶上
        if (active && active !== o.id) {
          el.style.opacity = '0';
          return;
        }
        const far = camera.position.distanceTo(new THREE.Vector3(o.x, 0, o.z));
        // 远看只保留 5 个主景点 + 西北大学，简模标签拉近后才出现，画面干净
        if (o.simple && !o.campus && far > 225 && active !== o.id) {
          el.style.opacity = '0';
          return;
        }
        const ly = o.campus ? o.topY + 0.5 : (o.simple ? o.topY * 0.85 + 0.5 : o.topY + 0.65);
        tmpV.set(o.x, ly, o.z).project(camera);
        const sx = (tmpV.x * 0.5 + 0.5) * W();
        let sy = (-tmpV.y * 0.5 + 0.5) * H();
        if (tmpV.z >= 1 || sx < 12 || sx > W() - 12 || sy < 30 || sy > H() - 14) {
          el.style.opacity = '0';
          return;
        }
        const hw = (el.offsetWidth || 80) * 0.5;
        let sxFinal = sx;
        // 避免标签压在左侧列表卡片或左下天气卡上：贴近左栏边缘的主标签向右轻推
        if (!o.simple || o.campus) {
          if (sxFinal - hw < 230 && sy > 64 && sy < H() - 40) sxFinal = 230 + hw;
          if (sxFinal - hw < 186 && sy > H() - 132) sy = H() - 136;
        } else if (sxFinal - hw < 226 && sy > 64 && sy < H() - 40) {
          el.style.opacity = '0';
          return;
        }
        for (let k = 0; k < 10; k++) {
          const hit = placed.find((q) => Math.abs(q.x - sxFinal) < (q.hw + hw + 10) && Math.abs(q.y - sy) < 27);
          if (!hit) break;
          sy = hit.y - 27;
        }
        if (sy < 30 || sxFinal + hw > W() - 6) {
          el.style.opacity = '0';
          return;
        }
        placed.push({ x: sxFinal, y: sy, hw });
        el.style.left = sxFinal + 'px';
        el.style.top = sy + 'px';
        el.style.opacity = '1';
      });
    }
    controls.update();
    renderer.render(scene, camera);
    requestAnimationFrame(tick);
  }

  addEventListener('resize', () => {
    camera.aspect = W() / H();
    camera.updateProjectionMatrix();
    renderer.setSize(W(), H());
    // 窗口尺寸变了就重新算默认机位距离；只有用户还没动过镜头、也没在聚焦某个景点时才自动归位
    updateHomeDist();
    if (!userMoved && !active) {
      camera.position.copy(HOME_POS);
      controls.target.copy(HOME_TGT);
      controls.update();
    }
  });

  setMode('day');
  requestAnimationFrame(tick);
  onStatus('');

  return {
    scene, camera, renderer, controls,
    focus, resetView, setMode, select,
    setTime, setAutoTime, setWeather,
    // 路线模块用：按景点 id 取世界坐标（与建筑放置共用 GEO + project，保证金线精确落在建筑旁）
    getSpotPos(id) {
      const g = GEO[id];
      if (!g) return null;
      const [x, z] = project(g[0], g[1]);
      return { x, z };
    },
    blur() { active = null; },
    get mode() { return curMode; },
    get time() { return tod; },
    get autoTime() { return autoTime; },
    set onSelect(fn) { api.onSelect = fn; },
    set onHover(fn) { api.onHover = fn; },
    objects: objs,
    stats: { buildings: boxes.length, trees: treePts.length, plateW: PW, plateD: PD },
  };
}
