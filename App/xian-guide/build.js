import*as THREE from 'three';
// 通用材质
const mat = (c, e=0x000000, ei=0) =>
  new THREE.MeshStandardMaterial({ color:c, emissive:e, emissiveIntensity:ei, roughness:.8 });
const box = (w,h,d,m,x,y,z,g=new THREE.Group()) => {
  const b = new THREE.Mesh(new THREE.BoxGeometry(w,h,d), m);
  b.position.set(x,y,z); g.add(b); return b;
};
// 攒尖/庑殿顶：四棱锥压扁
const hipRoof = (w,h,d,m,x,y,z,g) => {
  const r = new THREE.Mesh(new THREE.ConeGeometry(Math.max(w,d)*.78, h, 4), m);
  r.rotation.y = Math.PI/4; r.scale.set(w/Math.max(w,d), 1, d/Math.max(w,d));
  r.position.set(x,y,z); g.add(r); return r;
};

//五个地标（程序化建模）
export function buildZhonglou(){            // 钟楼：石基座 + 朱红木身 + 双重绿檐 + 金顶 
  const g = new THREE.Group();
  box(14,2.5,14, mat(0x5a5f6e), 0,1.25,0, g);                    // 石台基
  box(11,.7,11, mat(0x3f4452), 0,2.85,0, g);                     // 台阶檐
  const wood = mat(0x8e2f22, 0x300b06, .4);
  box(8.6,5,8.6, wood, 0,5.6,0, g);                              // 一层木身
  const tile = mat(0x1f7a4d, 0x062410, .5);                      // 绿琉璃瓦
  hipRoof(12.4,2.6,12.4, tile, 0,9.4,0, g);                      // 一重檐
  box(6.8,3.6,6.8, wood, 0,12.3,0, g);                           // 二层木身
  hipRoof(9.6,2.4,9.6, tile, 0,15.3,0, g);                       // 二重檐
  const spire = new THREE.Mesh(new THREE.SphereGeometry(.9,12,10),
    mat(0xe8b458, 0x6b4c14, .9));                                 // 宝顶
  spire.position.y = 17.4; g.add(spire);
  const win = mat(0xffd88a, 0xffb45e, 1.2);                      // 暖窗
  box(4.6,2.2,.2, win, 0,5.6,4.32, g); box(4.6,2.2,.2, win, 0,5.6,-4.32, g);
  return g;
}
export function buildShaanxiMuseum(){       // 陕历博：白墙灰瓦 唐风现代馆 
  const g = new THREE.Group();
  const wall = mat(0xe8e2d4), roof = mat(0x4a5060);
  box(16,5,10, wall, 0,2.5,0, g);                                // 中央大厅
  hipRoof(18,2.8,12, roof, 0,6.4,0, g);                          // 中央大屋顶
  box(7,3.4,8, wall, -11,1.7,0, g);  hipRoof(8.4,1.8,9, roof, -11,4,0, g);   // 左翼
  box(7,3.4,8, wall, 11,1.7,0, g);   hipRoof(8.4,1.8,9, roof, 11,4,0, g);    // 右翼
  box(17.5,.5,11.5, mat(0x8b8f9c), 0,.25,0, g);                  // 基座
  box(10,2.6,.2, mat(0xffd88a,0xffb45e,1.1), 0,2.6,5.01, g);     // 正面暖窗带
  return g;
}
export function buildDayanta(){             // 大雁塔：七层楼阁式砖塔，逐层收分
  const g = new THREE.Group();
  const brick = mat(0xc7a16b, 0x241505, .25);
  const eave = mat(0x8a6a45);
  let w = 10, h = 0;
  for (let i=0;i<7;i++){
    const lh = 3.4 - i*.12;
    box(w,lh,w, brick, 0,h+lh/2,0, g);
    box(w+1.1,.5,w+1.1, eave, 0,h+lh+.25,0, g);                  // 每层檐
    const win = mat(0xffd88a,0xffb45e,1.1);
    box(1.2,1.5,.2, win, 0,h+lh/2, w/2+.01, g);
    h += lh + .6; w *= .88;
  }
  hipRoof(w+2.2,2.2,w+2.2, mat(0x5c4630), 0,h+.8,0, g);          // 塔顶
  return g;
}
export function buildTangMall(){            // 大唐不夜城：唐风建筑群 + 灯笼街
  const g = new THREE.Group();
  const wall = mat(0xd8cbb0), roof = mat(0x9e2f22, 0x2a0a06, .35);
  [-14,0,14].forEach((x,i)=>{                                    // 三座唐风殿宇
    box(9,4.2,7, wall, x,2.1,0, g);
    hipRoof(11,2.2,8.6, roof, x,5.2,0, g);
    box(5,2,.2, mat(0xffd88a,0xffb45e,1.15), x,2.4,3.51, g);
    if(i===1){ box(11,.6,8.4, mat(0x6b7280), x,.3,0, g); }       // 中殿台基
  });
  const lanternMat = mat(0xff3b30, 0xff2a20, 1.4);
  g.userData.lanterns = [];
  for (let i=0;i<8;i++){                                         // 一排红灯笼
    const s = new THREE.Mesh(new THREE.SphereGeometry(.55,10,8), lanternMat.clone());
    s.position.set(-17.5 + i*5, 3.2, 6.5);
    g.add(s); g.userData.lanterns.push(s);
  }
  box(42,.14,5, mat(0x2a1416,0x5a2018,.5), 0,.07,6.5, g);        // 暖光街面
  return g;
}
export function buildMixc(){                // 万象城：现代玻璃 mall + 发光招牌
  const g = new THREE.Group();
  const glass = mat(0x2b4a6b, 0x0a1a2e, .6);
  box(18,7,12, glass, 0,3.5,0, g);
  box(6,9.5,10, glass, 7,4.75,-1, g);                            // 高低错动体量
  const strip = mat(0x4cc9f0, 0x4cc9f0, 1.2);
  for (let i=0;i<3;i++) box(18.2,.5,.2, strip, 0,1.6+i*2.1,6.01, g);   // 横向灯带
  const sign = new THREE.Mesh(new THREE.PlaneGeometry(8,2),
    mat(0x111827, 0xffffff, .9));
  sign.position.set(0,8.2,6.1); g.add(sign);                     // 招牌底
  box(18.6,.5,12.6, mat(0x9fb3c8), 0,7.25,0, g);                 // 檐口线
  return g;
}
