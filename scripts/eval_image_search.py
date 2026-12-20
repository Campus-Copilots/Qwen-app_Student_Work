#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""图片检索评估：baseline / 新方式(无CLIP) / 新方式(CLIP) 对比。"""
import argparse, json, sys, time
from contextlib import closing
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.image_database import get_connection  # noqa
from src.image_search import ImageSearchEngine   # noqa

K = 3

def baseline_search(conn, query, top_k=K):
    """旧方式：只按景点名匹配 → 该景点 eligible 图按 image_id 前 top_k。"""
    spots = [r[0] for r in conn.execute(
        "SELECT DISTINCT spot_name FROM v_image_full WHERE review_status='审核通过' AND allow_use='是'")]
    hit = [s for s in spots if s and (s in query or s.split('（')[0] in query)]
    if not hit:
        return []
    ph = ','.join('?'*len(hit))
    rows = conn.execute(f"SELECT image_id FROM v_image_full WHERE review_status='审核通过' "
                        f"AND allow_use='是' AND spot_name IN ({ph}) ORDER BY image_id LIMIT ?",
                        hit + [top_k]).fetchall()
    return [r[0] for r in rows]

def metrics(queries, get_pred, conn, root):
    """get_pred(q) → list[dict]（image_id 等）"""
    n_exp = 0; psum = rsum = 0.0; top1 = 0; cov = 0
    ret_total = 0; rel_total = 0; invalid = 0; load_bad = 0
    empty_fp = 0; empty_n = 0; lat = []
    per_cat = {}
    for q in queries:
        E = set(q['expected_ids'])
        t0 = time.perf_counter()
        out = get_pred(q)
        lat.append((time.perf_counter() - t0) * 1000)
        P = [x['image_id'] for x in out]
        ids = set(P)
        ret_total += len(P)
        # invalid / load
        for x in out:
            if x.get('review_status') != '审核通过' or x.get('allow_use') != '是':
                invalid += 1
            p = root / (x.get('image_path') or x.get('file_path') or '')
            try:
                with Image.open(p) as im: im.verify()
            except Exception:
                load_bad += 1
        cat = per_cat.setdefault(q['category'], {'n': 0, 'exp': 0, 'p': 0.0, 'r': 0.0, 'top1': 0, 'hit': 0})
        cat['n'] += 1
        if E:
            n_exp += 1
            rel = len(ids & E); rel_total += rel
            p = rel / len(P) if P else 0.0
            r = rel / len(E)
            psum += p; rsum += r
            h = 1 if P and P[0] in E else 0
            top1 += h; cov += 1 if rel else 0
            cat['exp'] += 1; cat['p'] += p; cat['r'] += r; cat['top1'] += h; cat['hit'] += (1 if rel else 0)
        else:
            empty_n += 1
            empty_fp += 1 if P else 0
    n = max(1, n_exp)
    return {
        'n_queries': len(queries), 'n_expected_nonempty': n_exp, 'k': K,
        'precision_at_k': round(psum/n, 4), 'recall_at_k': round(rsum/n, 4),
        'top1_hit_rate': round(top1/n, 4), 'coverage_rate': round(cov/n, 4),
        'micro_precision': round(rel_total/ret_total, 4) if ret_total else 0.0,
        'empty_query_false_positive_rate': round(empty_fp/empty_n, 4) if empty_n else None,
        'invalid_return_rate': round(invalid/ret_total, 4) if ret_total else 0.0,
        'image_load_success_rate': round(1-load_bad/ret_total, 4) if ret_total else 1.0,
        'avg_latency_ms': round(sum(lat)/len(lat), 1),
        'total_returned': ret_total,
        'per_category': {c: {'n': v['n'], 'precision_at_k': round(v['p']/max(1,v['exp']),3),
                              'recall_at_k': round(v['r']/max(1,v['exp']),3)} for c,v in per_cat.items()},
    }

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--eval', default=str(ROOT/'eval/image_eval_queries.json'))
    ap.add_argument('--out', default=str(ROOT/'reports/image_search_eval_report.json'))
    ap.add_argument('--k', type=int, default=3)
    a = ap.parse_args()
    queries = json.loads(Path(a.eval).read_text(encoding='utf-8'))
    conn = get_connection()
    eng = ImageSearchEngine(use_clip=True)

    systems = {}
    # baseline needs conn open across loop
    systems['baseline_spot_only'] = lambda q: [
        {'image_id': i, 'review_status': '审核通过', 'allow_use': '是',
         'image_path': conn.execute("SELECT file_path FROM image WHERE image_id=?", (i,)).fetchone()[0]}
        for i in baseline_search(conn, q['query'], a.k)]
    systems['new_no_clip'] = lambda q: eng.search(q['query'], top_k=a.k, use_clip=False)['results']
    systems['new_clip'] = lambda q: eng.search(q['query'], top_k=a.k, use_clip=True)['results']

    res = {}
    for name, fn in systems.items():
        res[name] = metrics(queries, fn, conn, ROOT)
        print(name, {k: res[name][k] for k in ('precision_at_k','recall_at_k','top1_hit_rate','coverage_rate','invalid_return_rate','image_load_success_rate','avg_latency_ms')})

    report = {'eval_file': a.eval, 'n_queries': len(queries), 'k': a.k,
              'note': 'expected_ids 来自采集时的 spot/scene/time 标签（silver label，非独立人工）。',
              'systems': res}
    Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    print('saved', a.out)

if __name__ == '__main__':
    main()
