"""前史: 開始年より前の年を簡易計算で進める。

レースの明細は作らず、馬ごとに1年分の成績(出走数・勝利・賞金・クラス)をまとめて決める。
重賞は実際の番組どおりに1レースずつ勝ち馬を決め、history_winner に残す。
"""
import math

from . import breeding, genetics, lifecycle, racedata, season

CLASS_ORDER = ['newcomer', 'maiden', '1win', '2win', '3win', 'open']
CLASS_OFFSET = {'newcomer': 0.0, 'maiden': 0.0, '1win': 0.8, '2win': 1.35, '3win': 1.8, 'open': 2.2}
CLASS_PRIZE = {'newcomer': 720, 'maiden': 560, '1win': 800, '2win': 1130, '3win': 1550, 'open': 2400}


def _sig(x):
    return 1 / (1 + math.exp(-x))


def _best(h, age):
    surf = '芝' if h.pot['turf'] >= h.pot['dirt'] else 'ダ'
    return genetics.rating(h.pot, age, surf, h.pot['dist'])


def _season(w, y, racing):
    rng = w.rng
    groups = {}
    for h in racing:
        a = min(h.age(y), 4)
        r = _best(h, h.age(y) + 0.5)
        h.tmp['r'] = r
        groups.setdefault(a, []).append(r)
    stats = {}
    for a, rs in groups.items():
        m = sum(rs) / len(rs)
        sd = math.sqrt(sum((x - m) ** 2 for x in rs) / max(1, len(rs) - 1)) or 1
        stats[a] = (m, sd)
    for h in racing:
        a = h.age(y)
        m, sd = stats[min(a, 4)]
        z = (h.tmp['r'] - m) / sd
        h.tmp['z'] = z
        if a == 2:
            n = rng.choice([0, 1, 2, 3, 4]) if genetics.growth_type(h.pot['growth']) != '晩成' else rng.choice([0, 0, 1, 2])
        elif a == 3:
            n = rng.randint(4, 9)
        else:
            n = rng.randint(3, 8)
        n = max(0, int(n * (0.7 + h.pot['health'] / 160)))
        for _ in range(n):
            if h.starts == 0:
                h.debut_date = f'{y}-07-01' if a == 2 else f'{y}-01-15'
            h.starts += 1
            off = CLASS_OFFSET[h.cls]
            x = 2.0 * (z - off)
            u = rng.random()
            p1 = _sig(x - 1.9)
            p2 = p1 + _sig(x - 2.3)
            p3 = p2 + _sig(x - 2.5)
            prize = CLASS_PRIZE[h.cls]
            if u < p1:
                h.wins += 1
                h.earnings += prize
                if h.cls != 'open':
                    h.cls = CLASS_ORDER[max(2, CLASS_ORDER.index(h.cls) + 1)]
            elif u < p2:
                h.seconds += 1
                h.earnings += int(prize * 0.4)
            elif u < p3:
                h.thirds += 1
                h.earnings += int(prize * 0.25)
            if h.cls == 'newcomer':
                h.cls = 'maiden'
        h.dirty = True


PH_G1_GO = 0.85  # 前史: 力のある馬が G1 に出る確率(G2・G3 は 0.55)
PH_DIST_BAND = 600   # 前史: 得意距離からこれ以上離れた重賞には出ない


def _graded(w, y, racing):
    """重賞の勝ち馬を決める。"""
    rng = w.rng
    rows = []
    for race in racedata.named_races():
        if race['grade'] not in ('G1', 'G2', 'G3'):
            continue
        cands = []
        for h in racing:
            if h.tmp.get('graded', 0) >= 5:   # 重賞は年5戦まで
                continue
            # 得意な距離・馬場から大きく外れるレースには出ない
            if abs(race['distance'] - h.pot['dist']) > PH_DIST_BAND:
                continue
            apt = h.pot['turf'] - h.pot['dirt']
            if race['surface'] == '芝' and apt < -8 or race['surface'] == 'ダ' and apt > 8:
                continue
            if race['grade'] == 'G1' and race['age'] == '2' and h.tmp.get('g1_2yo'):
                continue   # 2歳 G1 は1つだけ
            # G1 馬は G1 を目標に使う(本編のローテーションと同じく G3 には出ず、G2 も半分は見送る)
            if h.g1_wins and (race['grade'] == 'G3' or race['grade'] == 'G2' and rng.random() < 0.5):
                continue
            a = h.age(y)
            if race['age'] == '2' and a != 2 or race['age'] == '3' and a != 3:
                continue
            if race['age'] == '3+' and a < 3 or race['age'] == '4+' and a < 4:
                continue
            if race['sex'] == '牝' and h.sex != '牝':
                continue
            if race['age'] in ('2', '3'):
                if h.cls in ('newcomer', 'maiden') and not (a == 2 and h.wins == 0 and h.starts > 0):
                    continue
            elif h.cls != 'open':
                continue
            frac = (race['week'] - 0.5) / 52
            r = genetics.rating(h.pot, a + frac, race['surface'], race['distance'])
            cands.append((r, h))
        if len(cands) < 5:
            continue
        cands.sort(key=lambda x: -x[0])
        # 上位馬がすべてに出るわけではない(ローテーション)。G1 は目標にする馬が多い
        go = PH_G1_GO if race['grade'] == 'G1' else 0.55
        cands = [c for c in cands if rng.random() < go]
        field = cands[:16]
        if len(field) < 5:
            continue
        perf = sorted(((r + rng.gauss(0, 3.5), h) for r, h in field), key=lambda x: -x[0])
        for pos, (_p, h) in enumerate(perf[:3]):
            share = (1.0, 0.4, 0.25)[pos]
            h.earnings += int(race['prize'] * share)
            if pos == 0:
                h.wins += 1
                h.grade_wins += 1
                if race['grade'] == 'G1':
                    h.g1_wins += 1
                h.cls = 'open'
                rows.append((y, race['name'], race['grade'], h.id))
            elif pos == 1:
                h.seconds += 1
            else:
                h.thirds += 1
            h.dirty = True
        for _p, h in perf:
            h.starts += 1
            h.tmp['graded'] = h.tmp.get('graded', 0) + 1
            if race['grade'] == 'G1' and race['age'] == '2':
                h.tmp['g1_2yo'] = True
    w.con.executemany('INSERT INTO history_winner(year, race_name, grade, horse_id) VALUES (?,?,?,?)', rows)


def _retire(w, y, racing):
    rng = w.rng
    out = []
    for h in racing:
        a = h.age(y)
        z = h.tmp.get('z', 0)
        p = {2: 0.04, 3: 0.2, 4: 0.25, 5: 0.35, 6: 0.5, 7: 0.65}.get(a, 0.85)
        if a >= 3 and h.cls in ('newcomer', 'maiden'):
            p = 0.9
        if z < -1:
            p += 0.2
        if h.cls == 'open' and z > 1:
            p *= 0.6
        if h.sex == '牝' and a >= 4:
            p += 0.15
        p += max(0, 55 - h.pot['health']) / 150
        if rng.random() < p:
            h.retire_date = f'{y}-12-28'
            h.retire_reason = '引退'
            out.append(h)
    return out


def run_year(w, y):
    w.year = y
    foals = breeding.births(w, y)
    breeding.update_drift(w, foals)
    pairs = breeding.plan_matings(w, y)
    breeding.do_matings(w, y, pairs)
    lifecycle.assign_owners(w, [h for h in w.horses.values() if h.birth_year == y - 1 and h.status == 'foal'])
    # 2歳: 本編(season.new_year)と同じく、評価の高い順に JRA_SHARE の割合だけ JRA に登録し、残りは地方へ
    two = [h for h in w.horses.values() if h.birth_year == y - 2 and h.status == 'foal']
    two.sort(key=lambda h: -(h.value or 0) - w.rng.gauss(0, 300))
    n_jra = int(len(two) * season.JRA_SHARE)
    for h in two[n_jra:]:
        h.status = 'retired'
        h.retire_reason = '地方移籍'
        h.retire_date = f'{y}-01-01'
        h.dirty = True
    lifecycle.register(w, two[:n_jra])
    racing = w.live('racing')
    for h in racing:
        h.prehistory = 1
        h.tmp['graded'] = 0
    _season(w, y, racing)
    _graded(w, y, racing)
    retirees = _retire(w, y, racing)
    breeding.retire_to_stud(w, retirees, f'{y}-12-28')
    breeding.cull_breeding_stock(w, y, f'{y}-12-28')
    w.flush(full=False)
    breeding.update_stud_fees(w)
    if y % 5 == 0:
        w.prune_names()
