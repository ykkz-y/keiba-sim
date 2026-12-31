"""レース計算。

1. 各馬の「この日の実力」(eff)を、素質・成長・適性・調子・騎手・斤量・枠・ばらつきから出す。
2. eff から走破タイムを決める(標準タイム × 実力差)。スタミナ切れ・ハイペースでの失速は
   「最後の600mで失う時間(fade)」として分けて持つ。
3. 脚質と展開から、各馬の「スタートからの経過時間の曲線 t(x)」を作る。
   t(x) = T_core × R(x) + 位置取りの差 gap(x) + 失速 fade × L(x)
   この曲線から、200mごとのラップ・コーナー通過順・上り3F・着差を逆算する。
"""
import bisect
import math

from . import courses
from .genetics import clamp, growth_factor

SEC_PER_POINT = 0.0011   # 実力1ポイント = タイムの0.11%
SURFACE_W = 0.35         # 芝・ダート適性の効き(適性1あたりの実力ポイント)
NOISE = 3.4              # レースごとのばらつき(実力ポイント)

# 標準タイム(平均的な1勝クラスの馬、良馬場、平坦な場)
_STD = {
    '芝': [(1000, 56.5), (1200, 69.3), (1400, 82.0), (1500, 89.0), (1600, 94.5), (1800, 108.3), (2000, 121.0),
           (2200, 134.0), (2400, 147.0), (2600, 160.0), (3000, 185.5), (3200, 198.5), (3400, 212.0), (3600, 226.0)],
    'ダ': [(1000, 59.5), (1150, 69.0), (1200, 72.3), (1300, 79.0), (1400, 85.0), (1600, 97.5), (1700, 105.5),
           (1800, 113.0), (1900, 120.0), (2000, 126.5), (2100, 132.5), (2400, 152.0), (2500, 159.0)],
}
_VENUE_MOD = {  # タイムへの倍率
    '芝': {'札幌': 1.010, '函館': 1.010, '福島': 0.998, '新潟': 0.994, '東京': 1.000, '中山': 1.004,
           '中京': 1.004, '京都': 0.995, '阪神': 1.003, '小倉': 0.996},
    'ダ': {'札幌': 1.005, '函館': 1.005, '福島': 1.000, '新潟': 1.000, '東京': 1.000, '中山': 1.004,
           '中京': 1.004, '京都': 0.998, '阪神': 1.003, '小倉': 0.999},
}
_GOING_MOD = {'芝': {'良': 1.0, '稍重': 1.008, '重': 1.02, '不良': 1.035},
              'ダ': {'良': 1.0, '稍重': 0.995, '重': 0.99, '不良': 0.987}}
GOING_LEVEL = {'良': 0, '稍重': 1, '重': 2, '不良': 3}

STYLES = ['逃げ', '先行', '差し', '追込']
_STYLE_POS = {'逃げ': 0.0, '先行': 0.25, '差し': 0.6, '追込': 0.9}


# 前走からの週数ごとの能力の不利(1=連闘, 2=中1週, 3=中2週)
TIGHT_PENALTY = {0: 1.5, 1: 1.5, 2: 1.0, 3: 0.4}

def std_time(surface, distance):
    tbl = _STD[surface]
    ds = [d for d, _t in tbl]
    i = bisect.bisect_left(ds, distance)
    if i < len(ds) and ds[i] == distance:
        return tbl[i][1]
    i = clamp(i, 1, len(ds) - 1)
    (d0, t0), (d1, t1) = tbl[i - 1], tbl[i]
    v0, v1 = d0 / t0, d1 / t1
    v = v0 + (v1 - v0) * (distance - d0) / (d1 - d0)
    return distance / v


def ref_time(course, going):
    # 地方の砂は深く、JRAのダートより時計がかかる
    mod = (_VENUE_MOD[course.surface].get(course.venue) or _OVERSEAS_MOD.get((course.venue, course.surface))
           or _NAR_MOD.get(course.venue, 1.012))
    return std_time(course.surface, course.distance) * mod * _GOING_MOD[course.surface][going]


# 海外: 欧州は芝が深く起伏があり時計がかかる。米国のダートは速い
_OVERSEAS_MOD = {('ロンシャン', '芝'): 1.035, ('ドーヴィル', '芝'): 1.02, ('アスコット', '芝'): 1.04,
                 ('エプソム', '芝'): 1.025, ('グッドウッド', '芝'): 1.02, ('ヨーク', '芝'): 1.02,
                 ('レパーズタウン', '芝'): 1.03, ('メイダン', '芝'): 1.0, ('メイダン', 'ダ'): 1.0,
                 ('キングアブドゥルアジーズ', 'ダ'): 0.995, ('シャティン', '芝'): 0.995,
                 ('チャーチルダウンズ', 'ダ'): 0.985, ('サンタアニタ', 'ダ'): 0.985, ('サンタアニタ', '芝'): 0.995,
                 ('フレミントン', '芝'): 1.0, ('ムーニーヴァレー', '芝'): 1.005, ('コーフィールド', '芝'): 1.0}
_NAR_MOD = {'大井': 1.008, '川崎': 1.010, '船橋': 1.008, '浦和': 1.012, '門別': 1.015, '盛岡': 1.006,
            '金沢': 1.015, '名古屋': 1.012, '園田': 1.012, '高知': 1.02, '佐賀': 1.015}


def current(h, key, age):
    return h.pot[key] * growth_factor(h.pot['growth'], age)


def core_ability(h, age):
    """距離・馬場によらない基礎の強さ。"""
    g = growth_factor(h.pot['growth'], age)
    p = h.pot
    return g * (0.36 * p['speed'] + 0.16 * p['sharp'] + 0.12 * p['power'] + 0.10 * p['guts']
                + 0.08 * p['start'] + 0.06 * p['wisdom'] + 0.12 * p['stamina'])


def style_of(h):
    """脚質。先行力・瞬発力・気性から決まる。"""
    p = h.pot
    x = (p['start'] - 50) * 1.0 - (p['sharp'] - 50) * 0.7 + (p['temper'] < 40) * 6 + (h.hand or 0) * 0
    if x > 14:
        return '逃げ'
    if x > 0:
        return '先行'
    if x > -14:
        return '差し'
    return '追込'


def aptitude(h, course, going, age):
    """コース・距離・馬場への適性による補正(実力ポイント)。"""
    p = h.pot
    d = course.distance
    v = 0.0
    apt = p['turf'] if course.surface == '芝' else p['dirt']
    v += (apt - 50) * SURFACE_W
    # 得意距離から外れるほど不利。長すぎる方がより厳しい
    # ただしスピードとスタミナを兼ね備えた馬(まれ)は距離の幅が広い
    dd = (d - p['dist']) / 400
    versatile = clamp((min(p['speed'], p['stamina']) - 62) / 14, 0.0, 1.0)
    ad = abs(dd)
    shape = ad * ad if ad <= 1 else 2 * ad - 1   # 400m までは2乗、その先は1次で増える
    v -= shape * (2.0 if dd > 0 else 1.4) * (1 - 0.5 * versatile)
    if course.surface == 'ダ':
        v += (current(h, 'power', age) - 50) * 0.06
    if course.slope:
        v += (current(h, 'power', age) - 50) * 0.03
    if course.surface == '芝':
        v += (current(h, 'sharp', age) - 50) * 0.04 * (course.straight / 400 - 0.8)
    lv = GOING_LEVEL[going]
    if lv:
        v += (p['heavy'] - 50) * 0.06 * lv
    if course.direction in ('右', '左'):
        v += (h.hand or 0) * (0.3 if course.direction == '右' else -0.3)
    v += h.venue_aff.get(course.venue, 0.0)
    return v


def _lap_shape(course, n_seg, first_len, pace):
    """先頭の馬の区間ごとの所要時間の比率(合計1)。pace: 正=ハイペース。"""
    d = course.distance
    if d <= 1200:
        late = 1.01
    elif d <= 1600:
        late = 1.01 - (d - 1200) / 400 * 0.04
    elif d <= 2000:
        late = 0.97 - (d - 1600) / 400 * 0.02
    else:
        late = 0.955
    if course.surface == 'ダ':
        late += 0.03
    w = []
    for k in range(n_seg):
        seg_len = first_len if k == 0 else 200
        f = 1.0
        if k == 0:
            f = 1.05 if seg_len >= 200 else 1.18
        frac = (k + 0.5) / n_seg
        rem = n_seg - k
        if rem <= 3:
            # 残り600〜400mで最も速く、最後の200mはやや落ちる
            f *= (late + {3: 0.0, 2: -0.015, 1: 0.03}[rem]) * (1 + 0.018 * pace)
        elif frac < 0.4:
            f *= 1 - 0.02 * pace
        w.append(f * seg_len / 200)
    tot = sum(w)
    return [x / tot for x in w]


def margin_text(dt):
    """タイム差(秒)から着差表記。1馬身≒0.17秒。"""
    L = dt / 0.17
    if L < 0.05:
        return '同着' if dt == 0 else 'ハナ'
    if L < 0.15:
        return 'アタマ'
    if L < 0.35:
        return 'クビ'
    for thr, s in ((0.6, '1/2'), (0.85, '3/4'), (1.1, '1'), (1.35, '1.1/4'), (1.6, '1.1/2'), (1.85, '1.3/4'),
                   (2.25, '2'), (2.75, '2.1/2'), (3.25, '3'), (3.75, '3.1/2'), (4.5, '4'), (5.5, '5'), (6.5, '6'),
                   (7.5, '7'), (8.5, '8'), (9.5, '9'), (10.5, '10')):
        if L < thr:
            return s
    return '大差'


def run(race, entries, rng, par, detail=True):
    """1レースを計算する。

    race: dict(venue, surface, distance, going, ...)
    entries: [dict(horse, age(小数), jockey_skill, trainer_skill, impost, frame, number,
                   condition, interval(週), weight_diff)]
    戻り値: (results, info)
      results: 各馬 dict(entry, finish, time, margin, corners, last3f, status, eff)
      info: dict(laps, pace)
    """
    course = courses.course(race['venue'], race['surface'], race['distance'])
    going = race['going']
    d = course.distance
    T_ref = ref_time(course, going)
    n = len(entries)
    scale_d = math.sqrt(d / 2000)

    # ---- 展開: 逃げ・先行馬の数と先行力でペースが決まる ----
    styles = [style_of(e['horse']) for e in entries]
    n_front = sum(1 for s in styles if s == '逃げ') + 0.4 * sum(1 for s in styles if s == '先行')
    pace = clamp(0.45 * (n_front - 2.0) + rng.gauss(0, 0.55), -1.6, 1.6)
    pace_label = 'H' if pace > 0.5 else 'S' if pace < -0.5 else 'M'

    runners = []
    for e, st in zip(entries, styles):
        h = e['horse']
        age = e['age']
        eff = core_ability(h, age) + aptitude(h, course, going, age)
        eff += 3.0 * e.get('condition', 0.0)
        iv = e.get('interval')
        if iv is not None:
            if iv >= 12:
                eff -= 1.2
            else:   # 間隔を詰めると疲れが残る(連闘・中1週ははっきり、中2週は少し不利)
                eff -= TIGHT_PENALTY.get(iv, 0.0)
        if abs(e.get('weight_diff', 0)) >= 12:
            eff -= 1.0
        eff += (e.get('jockey_skill', 50) - 50) * 0.06
        eff += e.get('adj', 0.0)   # 所属による補正(地方所属馬の調教環境など)
        eff += (e.get('trainer_skill', 50) - 50) * 0.04
        eff -= (e['impost'] - 55) * 0.9
        if d <= 1600 and course.surface == '芝':
            eff += (n / 2 - e['number']) * 0.04
        eff += rng.gauss(0, NOISE)

        pos = clamp(_STYLE_POS[st] + rng.gauss(0, 0.08), 0, 1)
        gap = (pos * 2.2 + rng.gauss(0, 0.15)) * scale_d
        fade = 0.0
        extra = 0.0
        events = []
        # 出遅れ
        start = current(h, 'start', age)
        p_late = 0.025 + max(0, 50 - start) / 500 + max(0, 40 - h.pot['temper']) / 400
        if rng.random() < p_late:
            loss = rng.uniform(0.3, 1.2)
            gap += loss
            extra += loss * 0.5
            events.append('出遅れ')
        # 掛かり(気性難)
        if rng.random() < max(0, 48 - h.pot['temper']) / 120:
            fade += rng.uniform(0.2, 0.8)
            events.append('掛かり')
        # 不利
        if rng.random() < 0.05:
            extra += rng.uniform(0.1, 0.6)
            events.append('不利')
        # スタミナ: 距離に必要な量に足りないと最後に失速する(根性で少し粘る)
        need = 30 + (d - 1000) / 2600 * 60
        sta = current(h, 'stamina', age)
        guts = current(h, 'guts', age)
        fade += max(0.0, need - sta) * 0.06 * (d / 2000) * (1.15 - guts / 200)
        # ペース: ハイペースは前の馬、スローは後ろの馬に不利
        if pace > 0:
            fade += 0.30 * pace * (1 - pos)
        else:
            extra += 0.25 * (-pace) * pos
        T_core = T_ref * (1 - SEC_PER_POINT * (eff - par)) + extra
        runners.append(dict(entry=e, eff=eff, pos=pos, gap=gap, fade=fade, T_core=T_core,
                            T=T_core + fade, style=st, events=events, status=''))

    # 競走中止(まれ)
    for r in runners:
        if rng.random() < 0.002:
            r['status'] = '中止'
            r['stop_at'] = rng.uniform(0.2, 0.9) * d

    finishers = [r for r in runners if not r['status']]
    finishers.sort(key=lambda r: r['T'])
    for i, r in enumerate(finishers):
        r['finish'] = i + 1

    if not detail:
        for r in runners:
            if not r['status']:
                r['time'] = round(r['T'], 1)
        return runners, dict(laps='', pace=pace_label)

    # ---- 道中の時間曲線 ----
    first_len = d % 200 or 200
    n_seg = (d - first_len) // 200 + 1
    shape = _lap_shape(course, n_seg, first_len, pace)
    marks = [first_len + 200 * k for k in range(n_seg)]   # 各区間の終点(スタートから)
    cum = []
    c = 0.0
    for s in shape:
        c += s
        cum.append(c)

    def R(x):
        if x <= 0:
            return 0.0
        i = bisect.bisect_left(marks, x)
        if i >= len(marks):
            return 1.0
        x0 = marks[i - 1] if i > 0 else 0
        c0 = cum[i - 1] if i > 0 else 0.0
        return c0 + (cum[i] - c0) * (x - x0) / (marks[i] - x0)

    base_T = sorted(r['T_core'] for r in finishers)[len(finishers) // 2]
    settle = min(600, 0.3 * d)
    # 位置取りの差は3コーナー付近まで保ち、4コーナーまでに4割を詰め、残りは直線の前半ほど多く詰める
    c4 = d - course.straight
    c3 = max(settle, c4 - 300)

    def t_at(r, x):
        g = r['gap']
        if x <= settle:
            g *= x / settle
        elif x <= c3:
            pass
        elif x <= c4:
            g *= 1 - 0.4 * (x - c3) / (c4 - c3)
        else:
            g *= 0.6 * (1 - (x - c4) / (d - c4)) ** 2
        lf = 0.0 if x <= d - 600 else (x - (d - 600)) / 600
        rx = R(x)
        # 前半は全馬が共通のペースで流れ、実力の差は主に後半に表れる
        return base_T * rx + (r['T_core'] - base_T) * rx ** 3 + g + r['fade'] * lf

    # ラップ: 各地点で最も早く通過した馬の時刻の差
    lead = [min(t_at(r, x) for r in finishers) for x in marks]
    lead[-1] = finishers[0]['T']
    laps = [round(lead[0], 1)] + [round(lead[k] - lead[k - 1], 1) for k in range(1, n_seg)]

    # コーナー通過順(競走中止の馬は止まった地点より前のコーナーだけ)
    pts = course.corner_points()
    for r in runners:
        r['corners'] = []
    for x in pts:
        alive = [r for r in runners if not r['status'] or r['stop_at'] > x]
        order = sorted(alive, key=lambda r: t_at(r, x) + rng.gauss(0, 0.02))
        for i, r in enumerate(order):
            r['corners'].append(str(i + 1))

    win_t = finishers[0]['T']
    prev_t = win_t
    for r in finishers:
        r['time'] = round(r['T'], 1)
        r['last3f'] = round(r['T'] - t_at(r, d - 600), 1) if d > 600 else round(r['T'], 1)
        r['margin'] = '' if r['finish'] == 1 else margin_text(r['T'] - prev_t)
        prev_t = r['T']
    for r in runners:
        r['corners'] = '-'.join(r['corners'])
    return runners, dict(laps=','.join(f'{x:.1f}' for x in laps), pace=pace_label)
