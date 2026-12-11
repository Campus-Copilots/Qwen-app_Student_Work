/**
 * weather.js — 西安实时天气 + 太阳位置
 * ---------------------------------------------------------------------------
 * 数据源：Open-Meteo（https://open-meteo.com）免费、免 Key、开放 CORS，可直接在
 * 浏览器里 fetch，不需要经过我们的 Python 后端。
 *
 * 职责：
 *   1. 拉西安实况（天气代码 / 云量 / 风 / 温度 / 湿度 / 降水）
 *   2. WMO 4677 天气代码 → 场景档位 condition
 *   3. NOAA 简化算法算太阳高度角/方位角（决定此刻是晨、昼、暮还是夜）
 *   4. localStorage 缓存 + 断网兜底，保证画面不空白
 * 不依赖 Three.js，可以单独用。
 */

export const XIAN = { name: '西安', lat: 34.3416, lon: 108.9398, tz: 'Asia/Shanghai' };

const CACHE_KEY = 'xian-weather-v1';
const CACHE_TTL = 10 * 60 * 1000;   // 实况 15 分钟一更，10 分钟轮询足够
const CACHE_MAX = 12 * 3600 * 1000;

/* ------------------------------------------------------------------ 档位表
 * cloud  云量 0–1        rain / snow 降水强度 0–1      fogAmt 雾浓度 0–1
 * sat    饱和度保留比例   dim 整体亮度系数              fogNear/Far 场景雾
 * exp    曝光              css  对应的 atmosphere.css 类名
 */
export const PRESETS = {
  clear:     { label: '晴',     cloud: 0.04, rain: 0,    snow: 0,    fogAmt: 0.00, wind: 0.25, sat: 1.00, dim: 1.00, fogNear: 110, fogFar: 235, exp: 1.00, css: 'clear'  },
  partly:    { label: '多云',   cloud: 0.52, rain: 0,    snow: 0,    fogAmt: 0.04, wind: 0.40, sat: 0.94, dim: 0.95, fogNear: 100, fogFar: 225, exp: 0.99, css: 'cloudy' },
  overcast:  { label: '阴',     cloud: 0.96, rain: 0,    snow: 0,    fogAmt: 0.14, wind: 0.45, sat: 0.80, dim: 0.84, fogNear:  88, fogFar: 205, exp: 0.97, css: 'cloudy' },
  fog:       { label: '雾',     cloud: 0.60, rain: 0,    snow: 0,    fogAmt: 0.60, wind: 0.10, sat: 0.68, dim: 0.92, fogNear:  55, fogFar: 165, exp: 1.02, css: 'fog'    },
  drizzle:   { label: '毛毛雨', cloud: 0.90, rain: 0.32, snow: 0,    fogAmt: 0.22, wind: 0.35, sat: 0.82, dim: 0.88, fogNear:  80, fogFar: 215, exp: 0.98, css: 'rain'   },
  rain:      { label: '小雨',   cloud: 0.95, rain: 0.66, snow: 0,    fogAmt: 0.28, wind: 0.60, sat: 0.76, dim: 0.80, fogNear:  70, fogFar: 200, exp: 0.95, css: 'rain'   },
  heavyRain: { label: '大雨',   cloud: 1.00, rain: 1.00, snow: 0,    fogAmt: 0.36, wind: 0.90, sat: 0.66, dim: 0.70, fogNear:  55, fogFar: 175, exp: 0.91, css: 'rain'   },
  haze:      { label: '霾',     cloud: 0.55, rain: 0,    snow: 0,    fogAmt: 0.55, wind: 0.10, sat: 0.52, dim: 0.86, fogNear:  60, fogFar: 175, exp: 1.00, css: 'fog', fogTint: 0x6b5a44, fogTintAmt: 0.45 },
  snow:      { label: '雪',     cloud: 0.92, rain: 0,    snow: 0.85, fogAmt: 0.32, wind: 0.35, sat: 0.74, dim: 0.92, fogNear:  75, fogFar: 210, exp: 1.05, css: 'snow'   },
  thunder:   { label: '雷阵雨', cloud: 1.00, rain: 0.90, snow: 0,    fogAmt: 0.30, wind: 1.00, sat: 0.60, dim: 0.66, fogNear:  50, fogFar: 165, exp: 0.90, css: 'rain'   }
};

const WMO = [
  [0, 0, 'clear'], [1, 1, 'clear'], [2, 2, 'partly'], [3, 3, 'overcast'],
  [45, 48, 'fog'],
  [51, 57, 'drizzle'],
  [61, 63, 'rain'], [65, 65, 'heavyRain'], [66, 67, 'heavyRain'],
  [71, 77, 'snow'],
  [80, 81, 'rain'], [82, 82, 'heavyRain'], [85, 86, 'snow'],
  [95, 99, 'thunder']
];

/** WMO 天气代码 → 档位 key */
export function fromWmoCode(code) {
  if (code == null) return 'partly';
  for (const [lo, hi, key] of WMO) if (code >= lo && code <= hi) return key;
  return 'partly';
}

/* -------------------------------------------------------------- 太阳位置 */

/**
 * NOAA 简化太阳位置，误差 < 0.5°，够驱动天空配色。
 * @param {Date} date
 * @returns {{alt:number, az:number}} 弧度；az 自正北顺时针
 */
export function solarPosition(date, lat = XIAN.lat, lon = XIAN.lon) {
  const D = Math.PI / 180;
  const n = date.getTime() / 86400000 + 2440587.5 - 2451545.0;

  const L = (280.460 + 0.9856474 * n) % 360;
  const g = ((357.528 + 0.9856003 * n) % 360) * D;
  const lambda = (L + 1.915 * Math.sin(g) + 0.020 * Math.sin(2 * g)) * D;
  const eps = (23.439 - 0.0000004 * n) * D;

  const ra = Math.atan2(Math.cos(eps) * Math.sin(lambda), Math.cos(lambda));
  const dec = Math.asin(Math.sin(eps) * Math.sin(lambda));

  const gmst = (18.697374558 + 24.06570982441908 * n) % 24;
  const lst = gmst + lon / 15;
  const ha = lst * 15 * D - ra;
  const phi = lat * D;

  const alt = Math.asin(
    Math.sin(phi) * Math.sin(dec) + Math.cos(phi) * Math.cos(dec) * Math.cos(ha)
  );
  const az = Math.atan2(
    -Math.sin(ha) * Math.cos(dec),
    Math.sin(dec) * Math.cos(phi) - Math.cos(dec) * Math.sin(phi) * Math.cos(ha)
  );
  return { alt, az: (az + Math.PI * 2) % (Math.PI * 2) };
}

/** 太阳高度角 → 光线阶段（给页面挂 xa-time-* 用） */
export function phaseOf(altRad, date = new Date()) {
  const alt = (altRad * 180) / Math.PI;
  if (alt < -6) return 'night';
  if (alt < 2) {
    const h = Number(new Intl.DateTimeFormat('en-GB', {
      timeZone: XIAN.tz, hour: '2-digit', hour12: false
    }).format(date));
    return h < 12 ? 'dawn' : 'dusk';
  }
  if (alt < 14) return 'dawn';
  return 'day';
}

/* ------------------------------------------------------------------ 拉取 */

const nowMs = () => Date.now();

function normalize(json, at) {
  const cur = json.current || {};
  const condition = fromWmoCode(cur.weather_code);
  const sun = solarPosition(at);
  return {
    condition,
    preset: PRESETS[condition],
    code: cur.weather_code,
    temp: cur.temperature_2m,
    feels: cur.apparent_temperature,
    humidity: cur.relative_humidity_2m,
    cloud: cur.cloud_cover,
    precip: cur.precipitation,
    windSpeed: cur.wind_speed_10m,
    windDir: cur.wind_direction_10m,
    isDay: cur.is_day === 1,
    time: cur.time,
    sunrise: (json.daily?.sunrise || [])[0],
    sunset: (json.daily?.sunset || [])[0],
    sun,
    phase: phaseOf(sun.alt, at),
    fetchedAt: at.getTime(),
    source: 'open-meteo',
    stale: false
  };
}

export async function fetchXianWeather(opts = {}) {
  const { timeout = 8000, at = new Date(), prefer = 'local' } = opts;

  // 优先问自己的后端（和侧边栏天气同一份数据），失败再直连 Open-Meteo
  if (prefer === 'local') {
    try {
      const local = await fetchFromServer(at, timeout);
      if (local) {
        try { localStorage.setItem(CACHE_KEY, JSON.stringify(local)); } catch (_) { /* 隐私模式 */ }
        return local;
      }
    } catch (_) { /* 本地服务没起 / 没有这个接口，继续走公网 */ }
  }

  const url =
    'https://api.open-meteo.com/v1/forecast' +
    `?latitude=${XIAN.lat}&longitude=${XIAN.lon}` +
    '&current=temperature_2m,relative_humidity_2m,apparent_temperature,is_day,' +
    'precipitation,weather_code,cloud_cover,wind_speed_10m,wind_direction_10m' +
    '&daily=sunrise,sunset&timezone=Asia%2FShanghai&forecast_days=1';

  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeout);
  try {
    const res = await fetch(url, { signal: ctrl.signal, headers: { Accept: 'application/json' } });
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const data = normalize(await res.json(), at);
    try { localStorage.setItem(CACHE_KEY, JSON.stringify(data)); } catch (_) { /* 隐私模式 */ }
    return data;
  } finally {
    clearTimeout(timer);
  }
}

/* ---------------------------------------------------------------- 本地后端
 * App/main.py 里新增的 GET /api/weather，数据来自 skills.get_weather_data 同一个源。
 * 拿不到就返回 null，让上层回落到 Open-Meteo。
 * ---------------------------------------------------------------------- */

async function fetchFromServer(at, timeout) {
  if (!/^https?:$/.test(location.protocol)) return null;
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), Math.min(timeout, 6000));
  try {
    const res = await fetch('/api/weather', { signal: ctrl.signal, headers: { Accept: 'application/json' } });
    if (!res.ok) return null;
    const raw = await res.json();
    if (!raw || raw.ok === false) return null;
    return normalizeLocal(raw, at);
  } finally {
    clearTimeout(timer);
  }
}

/** 中文天气类型 → 档位 */
export function fromWeatherType(type = '') {
  const t = String(type);
  if (/雷/.test(t)) return 'thunder';
  if (/暴雨|大雨/.test(t)) return 'heavyRain';
  if (/雨夹雪|雪/.test(t)) return 'snow';
  if (/小雨|中雨|阵雨|雨/.test(t)) return 'rain';
  if (/霾|浮尘|扬沙|沙尘/.test(t)) return 'haze';
  if (/雾/.test(t)) return 'fog';
  if (/阴/.test(t)) return 'overcast';
  if (/多云|云/.test(t)) return 'partly';
  if (/晴/.test(t)) return 'clear';
  return 'partly';
}

function normalizeLocal(raw, at) {
  const condition = fromWeatherType(raw.type);
  const sun = solarPosition(at);
  return {
    condition,
    preset: PRESETS[condition],
    code: null,
    type: raw.type,
    temp: num(raw.temp),
    feels: null,
    humidity: num(raw.humidity),
    quality: raw.quality || null,
    aqi: num(raw.aqi),
    cloud: null,
    precip: null,
    windSpeed: null,
    windLevel: num(raw.windLevel),
    windDir: raw.windDir || null,
    isDay: sun.alt > 0,
    time: raw.updated || null,
    sunrise: raw.sunrise || null,
    sunset: raw.sunset || null,
    high: num(raw.high),
    low: num(raw.low),
    notice: raw.notice || '',
    sun,
    phase: phaseOf(sun.alt, at),
    fetchedAt: at.getTime(),
    source: 'local-api',
    stale: false
  };
}

const num = (v) => {
  if (v == null) return null;
  const n = parseFloat(String(v).replace(/[^\d.\-]/g, ''));
  return Number.isFinite(n) ? n : null;
};

export function readCache() {
  try {
    const raw = localStorage.getItem(CACHE_KEY);
    if (!raw) return null;
    const d = JSON.parse(raw);
    if (!d || nowMs() - d.fetchedAt > CACHE_MAX) return null;
    d.stale = true;
    return d;
  } catch (_) { return null; }
}

/** 断网兜底：按此刻的太阳位置给一个中性天气 */
export function fallbackWeather() {
  const at = new Date();
  const sun = solarPosition(at);
  const condition = 'partly';
  return {
    condition, preset: PRESETS[condition], code: 2,
    temp: null, humidity: null, cloud: 40, windSpeed: 8, windDir: 180,
    isDay: sun.alt > 0, sun, phase: phaseOf(sun.alt, at),
    fetchedAt: nowMs(), source: 'offline', stale: true
  };
}

/**
 * 订阅：立刻取一次，之后按 interval 轮询。失败时退回缓存/兜底。
 * @returns {() => void} 取消订阅
 */
export function watchWeather(onData, opts = {}) {
  const { interval = 10 * 60 * 1000, onError } = opts;
  let alive = true, timer = null;

  const tick = async () => {
    if (!alive) return;
    try {
      const data = await fetchXianWeather();
      if (alive) onData(data);
    } catch (err) {
      onError?.(err);
      const c = readCache() || fallbackWeather();
      if (alive) onData(c);
    }
    if (alive) timer = setTimeout(tick, interval);
  };

  tick();
  return () => { alive = false; clearTimeout(timer); };
}
