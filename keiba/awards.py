"""JRA賞(年度表彰)。その年の重賞の着順をポイント化して部門ごとに選ぶ。

ダートは現実と異なり「ダート短距離・マイル」(1600m以下)と「ダート中長距離」(1700m以上)の2部門。
"""

CATEGORIES = ['年度代表馬', '最優秀2歳牡馬', '最優秀2歳牝馬', '最優秀3歳牡馬', '最優秀3歳牝馬',
              '最優秀4歳以上牡馬', '最優秀4歳以上牝馬', '最優秀短距離馬', '最優秀ダート短距離・マイル馬',
              '最優秀ダート中長距離馬']
POINTS = {'G1': (10, 4, 2), 'G2': (4, 1.5, 0.5), 'G3': (2, 0.5, 0)}
from . import racedata  # noqa: E402

BIG = {'日本ダービー', '天皇賞(春)', '天皇賞(秋)', '宝塚記念', 'ジャパンC', '有馬記念'}


def compute(con, year):
    """year 年の受賞馬を決めて award テーブルに保存し、[(部門, 馬id, 点)] を返す。"""
    rows = con.execute(
        "SELECT r.horse_id, r.finish, c.grade, c.surface, c.distance, c.name, h.sex, h.birth_year, h.earnings "
        "FROM result r JOIN race c ON c.id=r.race_id JOIN horse h ON h.id=r.horse_id "
        "WHERE c.year=? AND c.grade IN ('G1','G2','G3','JpnI','JpnII','JpnIII') AND r.finish BETWEEN 1 AND 3 AND h.country IS NULL AND h.status<>'local'", (year,)).fetchall()
    if not rows:
        return []
    pts = {}
    info = {}
    for r in rows:
        p = POINTS[racedata.tier(r['grade'])][r['finish'] - 1]
        if r['finish'] == 1 and r['name'] in BIG:
            p += 2
        d = pts.setdefault(r['horse_id'], dict(total=0.0, turf_short=0.0, dirt_short=0.0, dirt_long=0.0))
        d['total'] += p
        if r['surface'] == '芝' and r['distance'] <= 1600:
            d['turf_short'] += p
        elif r['surface'] == 'ダ':
            d['dirt_short' if r['distance'] <= 1600 else 'dirt_long'] += p
        info[r['horse_id']] = (r['sex'], year - r['birth_year'], r['earnings'])

    def best(key, cond=lambda i: True):
        cands = [(d[key], info[h][2], h) for h, d in pts.items() if d[key] > 0 and cond(info[h])]
        if not cands:
            return None
        sc, _e, h = max(cands)
        return h, sc

    male = lambda i: i[0] != '牝'  # noqa: E731
    sel = {
        '年度代表馬': best('total'),
        '最優秀2歳牡馬': best('total', lambda i: i[1] == 2 and male(i)),
        '最優秀2歳牝馬': best('total', lambda i: i[1] == 2 and not male(i)),
        '最優秀3歳牡馬': best('total', lambda i: i[1] == 3 and male(i)),
        '最優秀3歳牝馬': best('total', lambda i: i[1] == 3 and not male(i)),
        '最優秀4歳以上牡馬': best('total', lambda i: i[1] >= 4 and male(i)),
        '最優秀4歳以上牝馬': best('total', lambda i: i[1] >= 4 and not male(i)),
        '最優秀短距離馬': best('turf_short'),
        '最優秀ダート短距離・マイル馬': best('dirt_short'),
        '最優秀ダート中長距離馬': best('dirt_long'),
    }
    con.execute('DELETE FROM award WHERE year=?', (year,))
    out = []
    for cat in CATEGORIES:
        if sel.get(cat):
            h, sc = sel[cat]
            out.append((year, cat, h, sc))
    con.executemany('INSERT INTO award(year, category, horse_id, score) VALUES (?,?,?,?)', out)
    return out
