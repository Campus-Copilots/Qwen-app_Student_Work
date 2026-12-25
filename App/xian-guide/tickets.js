// ===================== 门票 / 预约 / 优待参考数据 =====================
// 票价为平日参考价（元），优待政策与开放时间以景区官方当日公示为准。
// 票种：adult 成人 · student 全日制学生 · child 儿童(1.2–1.4m) · senior 老人(65+)
// kind: ticket 收费景点 · free 免费开放 · hub 交通枢纽/校园（免票）
export const TICKETS = {
  zhonglou: { kind: 'ticket', adult: 30, student: 15, child: 15, senior: 0,
    book: '现场窗口 / 官方线上渠道购票', channel: '钟鼓楼景区',
    note: '钟鼓楼联票 50 元；学生、6–18 岁、60–64 岁凭证半价，65 岁以上免票。' },
  gulou: { kind: 'ticket', adult: 30, student: 15, child: 15, senior: 0,
    book: '现场窗口 / 官方线上渠道购票', channel: '钟鼓楼景区',
    note: '与钟楼联票 50 元；优待政策同钟楼。' },
  dayanta: { kind: 'ticket', adult: 40, student: 20, child: 20, senior: 20,
    book: '大慈恩寺现场 / 线上购票', channel: '大慈恩寺 · 大雁塔',
    note: '寺院门票 40 元；登塔 25 元另计；学生、老人、儿童凭证半价。' },
  furongyuan: { kind: 'ticket', adult: 120, student: 60, child: 60, senior: 60,
    book: '官方公众号 / 线上平台实名购票', channel: '大唐芙蓉园',
    note: '旺季参考价 120 元；学生、65 岁以上、儿童凭证半价；演出票另购。' },
  yongningmen: { kind: 'ticket', adult: 54, student: 27, child: 27, senior: 27,
    book: '城墙景区现场 / 线上购票', channel: '西安明城墙',
    note: '城墙门票 54 元；学生、65 岁以上、1.2–1.4m 儿童半价；1.2m 以下免票。' },
  bingmayong: { kind: 'ticket', adult: 120, student: 60, child: 0, senior: 0,
    book: '秦始皇帝陵博物院公众号实名预约购票', channel: '兵马俑博物院',
    note: '16 周岁以下、65 岁以上凭证免票；全日制学生凭证半价；建议提前预约。' },
  huaqingchi: { kind: 'ticket', adult: 120, student: 60, child: 0, senior: 0,
    book: '华清宫公众号 / 线上平台实名购票', channel: '华清宫景区',
    note: '65 岁以上、1.2m 以下免票；学生半价；《长恨歌》演出票另购。' },
  qingzhensi: { kind: 'ticket', adult: 25, student: 12, child: 12, senior: 12,
    book: '寺院现场购票', channel: '化觉巷清真大寺',
    note: '女性着装需遮臂过膝；学生、老人、儿童凭证半价。' },

  /* 免费开放（部分需预约/登记） */
  shxbm: { kind: 'free', adult: 0, student: 0, child: 0, senior: 0,
    book: '官方公众号实名预约（免费）', channel: '陕西历史博物馆',
    note: '基本陈列免费，旺季建议提前 3–7 天预约；周一闭馆；壁画/何家村特展另购票。' },
  xiaoyanta: { kind: 'free', adult: 0, student: 0, child: 0, senior: 0,
    book: '西安博物院公众号实名预约（免费）', channel: '小雁塔 · 西安博物院',
    note: '凭预约码入园；周一闭馆（法定节假日除外）。' },
  daminggong: { kind: 'free', adult: 0, student: 0, child: 0, senior: 0,
    book: '遗址区免费进入', channel: '大明宫国家遗址公园',
    note: '遗址区免费；含丹凤门、含元殿等景点的套票参考 60 元，按需另购。' },
  bhc: { kind: 'free', adult: 0, student: 0, child: 0, senior: 0,
    book: '开放式步行街，无需预约', channel: '大唐不夜城', note: '街区免费，街头演出与灯光以现场时段为准。' },
  mixc: { kind: 'free', adult: 0, student: 0, child: 0, senior: 0,
    book: '商业综合体，免费进入', channel: '万象城 · 电视塔', note: '餐饮、电影、购物按消费另计。' },
  shuyuanmen: { kind: 'free', adult: 0, student: 0, child: 0, senior: 0,
    book: '开放式文化街区', channel: '书院门 · 碑林', note: '街区免费；碑林博物馆门票另购。' },
  guangrensi: { kind: 'free', adult: 0, student: 0, child: 0, senior: 0,
    book: '寺院现场登记入内', channel: '广仁寺', note: '衣着庄重，殿内请勿拍照。' },
  chenghuang: { kind: 'free', adult: 0, student: 0, child: 0, senior: 0,
    book: '开放式庙宇街区', channel: '城隍庙', note: '街区免费。' },
  yongxingfang: { kind: 'free', adult: 0, student: 0, child: 0, senior: 0,
    book: '开放式美食坊市', channel: '永兴坊', note: '街区免费，小吃按消费另计。' },
  xingshansi: { kind: 'free', adult: 0, student: 0, child: 0, senior: 0,
    book: '寺院现场登记', channel: '大兴善寺', note: '免费开放。' },
  qinglongsi: { kind: 'free', adult: 0, student: 0, child: 0, senior: 0,
    book: '寺院现场登记', channel: '青龙寺', note: '免费开放；春季樱花季人流较大。' },
  xingqinggong: { kind: 'free', adult: 0, student: 0, child: 0, senior: 0,
    book: '城市公园，免费进入', channel: '兴庆宫公园', note: '免费开放。' },
  qujiangchi: { kind: 'free', adult: 0, student: 0, child: 0, senior: 0,
    book: '城市遗址公园', channel: '曲江池遗址公园', note: '免费开放。' },
  huiminjie: { kind: 'free', adult: 0, student: 0, child: 0, senior: 0,
    book: '开放式美食街区', channel: '回民街 · 北院门', note: '街区免费，小吃按消费另计。' },

  /* 交通枢纽 / 校园：免票 */
  nwu: { kind: 'hub', adult: 0, student: 0, child: 0, senior: 0,
    book: '入校登记（凭有效证件）', channel: '西北大学', note: '校园参观按学校当日管理规定。' },
  xb: { kind: 'hub', adult: 0, student: 0, child: 0, senior: 0,
    book: '交通枢纽，免票进入', channel: '西安北站', note: '候车需凭车票。' },
  rail: { kind: 'hub', adult: 0, student: 0, child: 0, senior: 0,
    book: '交通枢纽，免票进入', channel: '西安火车站', note: '候车需凭车票。' },
  airport: { kind: 'hub', adult: 0, student: 0, child: 0, senior: 0,
    book: '航空枢纽，免票进入', channel: '咸阳国际机场', note: '候机需凭机票。' },
};

/* 票种定义：标签 + 单价取数字段 */
export const TICKET_TYPES = [
  { key: 'adult', label: '成人' },
  { key: 'student', label: '学生' },
  { key: 'child', label: '儿童' },
  { key: 'senior', label: '老人' },
];

export function ticketOf(id) { return TICKETS[id] || null; }

/* 单个景点按人数小计（元） */
export function ticketSubtotal(t, counts) {
  if (!t) return 0;
  return t.adult * counts.adult + t.student * counts.student +
         t.child * counts.child + t.senior * counts.senior;
}

export function fmtMoney(n) { return '¥' + Math.round(n); }
