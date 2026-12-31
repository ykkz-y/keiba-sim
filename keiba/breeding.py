"""生産: 種付け相手の選択、仔馬の誕生、種牡馬・繁殖牝馬の入れ替え、種付け料。"""
import math

from . import genetics
from .model import Horse

MAX_F = 0.07            # これを超える近交になる配合は避ける(2×3 までは許す)
STALLION_RETIRE_AGE = 24
MARE_RETIRE_AGE = 22
CONCEPTION = 0.82       # 受胎して無事に生まれる確率の基準(再種付けを含めた1年分。前史で使う)
POPULARITY = 2.5         # 牧場が人気の種牡馬に集まる強さ(種付け料の何乗に比例して選ぶか)
CONCEPTION_FIRST = 0.62   # 最初の種付けで受胎する確率
CONCEPTION_SECOND = 0.53  # 不受胎のあとの再種付けで受胎する確率(合わせて約0.82)


def bv_of(w, hid):
    h = w.horses.get(hid)
    if h:
        return h.bv
    row = w.con.execute('SELECT * FROM horse WHERE id=?', (hid,)).fetchone()
    if row is None:
        return None
    return {k: row[f'bv_{k}'] for k in genetics.TRAITS}


def dam_sire_line(w, dam):
    ds = dam.sire_id
    if not ds:
        return None
    h = w.horses.get(ds)
    if h:
        return h.line_id
    r = w.con.execute('SELECT line_id FROM horse WHERE id=?', (ds,)).fetchone()
    return r[0] if r else None


def make_foal(w, sire, dam, year, late=False):
    rng = w.rng
    F, crosses = genetics.inbreeding_of_mating(sire.id, dam.id, w.parents)
    cross_bv = []
    for aid, (_s, _d, f) in crosses.items():
        abv = bv_of(w, aid)
        if abv:
            cross_bv.append((abv, f))
    bv = genetics.child_bv(rng, sire.bv, dam.bv, (cross_bv, F), w.drift)
    nick = w.nicks.get((sire.line_id, dam_sire_line(w, dam)), 0.0)
    sex = '牡' if rng.random() < 0.5 else '牝'
    pot = genetics.potential(rng, bv, sex, F, nick)
    gene = genetics.inherit_color_gene(rng, sire.color_gene, dam.color_gene)
    hand, aff = genetics.birth_extras(rng)
    h = Horse(name=None, sex=sex, birth_year=year, color=genetics.color_name(gene, rng), color_gene=gene,
              sire_id=sire.id, dam_id=dam.id, family_id=dam.family_id, line_id=sire.line_id,
              breeder_id=dam.owner_id, trainer_id=None, status='foal',
              inbreed_f=round(F, 5), nick=round(nick, 2), bv=bv, pot=pot, hand=hand, venue_aff=aff,
              cls='newcomer', late=1 if late else None)
    return w.add_horse(h)


def update_drift(w, foals):
    """その年に生まれた世代の育種価平均の、基準値からのずれを記録する。"""
    if len(foals) < 50:
        return
    for k, (_n, mean, _sd, _e) in genetics.TRAITS.items():
        if k in ('dist', 'body', 'growth'):
            continue
        w.drift[k] = sum(f.bv[k] for f in foals) / len(foals) - mean


# ---- 評価 -------------------------------------------------------------------

def race_merit(h):
    """競走成績の評価点(種牡馬・繁殖入りの優先順位)。"""
    return h.earnings + 3000 * h.g1_wins + 800 * h.grade_wins


def update_stud_fees(w):
    """種牡馬の種付け料を、自身の競走成績と産駒成績から決める(年1回)。

    評価点で種牡馬を順位付けし、順位に応じて 30万〜3000万円(上位ほど急に高くなる)。
    """
    stats = _progeny_stats(w)
    scored = sorted(((_stud_score(w, s, stats), s) for s in w.live('stallion')), key=lambda x: x[0])
    n = len(scored)
    for i, (_sc, s) in enumerate(scored):
        fee = _fee_at((i + 0.5) / n)
        if fee != s.stud_fee:
            s.stud_fee = fee
            s.dirty = True


def _fee_at(p):
    return int(round(35 * math.exp(4.45 * p ** 6), -1))


def _progeny_stats(w):
    stats = {}
    q = ('SELECT sire_id, COUNT(*), SUM(earnings), SUM(grade_wins) '
         'FROM horse WHERE starts>0 AND sire_id IS NOT NULL GROUP BY sire_id')
    for sid, n, earn, gw in w.con.execute(q):
        stats[sid] = (n, earn or 0, gw or 0)
    return stats


def fee_for(w, h):
    """年の途中で種牡馬になった馬の種付け料(今いる種牡馬の中での順位から。週ごとにまとめて計算)。"""
    import bisect
    key = (w.year, w.week, len(w.live('stallion')))
    c = getattr(w, '_fee_for_cache', None)
    if not c or c[0] != key:
        stats = _progeny_stats(w)
        c = (key, stats, {s.id: _stud_score(w, s, stats) for s in w.live('stallion')})
        w._fee_for_cache = c
    _k, stats, scores = c
    others = sorted(v for sid, v in scores.items() if sid != h.id)
    if not others:
        return _fee_at(0.5)
    p = (bisect.bisect_left(others, _stud_score(w, h, stats)) + 0.5) / (len(others) + 1)
    return _fee_at(p)


def _stud_score(w, s, stats):
    """種牡馬の評価点(自身の競走成績と産駒成績)。"""
    n, earn, gw = stats.get(s.id, (0, 0, 0))
    own = math.log1p(race_merit(s) / 1000)            # 自身の成績
    if n >= 5:
        per = earn / n                                   # 産駒1頭あたり獲得賞金
        prog = math.log1p(per / 300) * 1.6 + min(gw, 30) * 0.05
        weight = min(1.0, n / 40)
    else:
        prog, weight = 0.0, 0.0
    score = own * (1 - 0.8 * weight) + prog * (0.2 + 0.8 * weight)
    if s.age(w.year) >= 18:
        score *= 0.9
    return score


def mare_score(w, m):
    """繁殖牝馬の評価(良い種牡馬を付けてもらえる順)。"""
    sire = w.horses.get(m.sire_id)
    sire_fee = sire.stud_fee if sire and sire.stud_fee else 50
    return math.log1p(race_merit(m) / 500) + 0.4 * math.log1p(sire_fee / 50)


# ---- 種付け -----------------------------------------------------------------

def book_caps(stallions):
    """種牡馬ごとの付けられる頭数(種付け料の順位が高いほど多い)と、順位(0〜1)。"""
    ss = sorted(stallions, key=lambda s: s.stud_fee)
    ns = len(ss)
    pct = {s.id: (i + 0.5) / ns for i, s in enumerate(ss)}
    return {s.id: int(40 + 160 * pct[s.id] ** 1.5) for s in ss}, pct


def plan_matings(w, year):
    """繁殖牝馬すべてに種付け相手を決め、[(mare, stallion)] を返す。"""
    rng = w.rng
    stallions = [s for s in w.live('stallion') if s.stud_fee]
    if not stallions:
        return []
    stallions.sort(key=lambda s: s.stud_fee)
    ns = len(stallions)
    s_pct = {s.id: (i + 0.5) / ns for i, s in enumerate(stallions)}
    book = {s.id: 0 for s in stallions}
    cap, _p = book_caps(stallions)
    mares = [m for m in w.live('broodmare') if 3 <= m.age(year) <= MARE_RETIRE_AGE]
    mares.sort(key=lambda m: -mare_score(w, m))
    nm = len(mares)
    pairs = []
    for i, m in enumerate(mares):
        if rng.random() < 0.06:   # 休養
            continue
        m_pct = 1 - (i + 0.5) / nm
        lo = max(0, int((m_pct - 0.3) * ns))
        hi = min(ns, int((m_pct + 0.15) * ns) + 1)
        window = stallions[lo:hi] or stallions
        # 格の釣り合う種牡馬の中から、人気(種付け料)の高いほど選ばれやすい(人気種牡馬は満口になる)
        cands = sorted(window, key=lambda s: -rng.random() ** (1 / (s.stud_fee ** POPULARITY
                                                                   * math.exp(-((m_pct - s_pct[s.id]) ** 2) / 0.05))))
        for s in cands[:20]:
            if book[s.id] >= cap[s.id] or s.id == m.sire_id:
                continue
            F, _c = genetics.inbreeding_of_mating(s.id, m.id, w.parents)
            if F > MAX_F:
                continue
            book[s.id] += 1
            pairs.append((m, s))
            break
    return pairs


def conception_rate(m, year, rnd=0):
    """受胎率。rnd=0 は再種付けも含めた1年の受胎率(前史用)、1 は最初の種付け、2 は再種付け。"""
    base = {0: CONCEPTION, 1: CONCEPTION_FIRST, 2: CONCEPTION_SECOND}[rnd]
    return max(0.2, base - max(0, m.age(year) - 15) * 0.03)


def do_matings(w, year, pairs, rnd=0):
    """種付けを記録し、受胎したかを返す [(mare, stallion, ok)]。誕生は翌年 births() で、この記録をもとに行う。"""
    rows = []
    out = []
    for m, s in pairs:
        ok = w.rng.random() < conception_rate(m, year, rnd)
        rows.append((year, m.id, s.id, None, '受胎' if ok else '不受胎', rnd or 1))
        out.append((m, s, ok))
    w.con.executemany('INSERT INTO mating(year, mare_id, stallion_id, foal_id, result, round) VALUES (?,?,?,?,?,?)', rows)
    return out


def births(w, year):
    """前年に受胎した繁殖牝馬から仔馬を誕生させる。"""
    foals = []
    rows = w.con.execute("SELECT rowid, mare_id, stallion_id, round FROM mating WHERE year=? AND result='受胎'",
                         (year - 1,)).fetchall()
    for rowid, mid, sid, rnd in rows:
        m = w.horses.get(mid)
        if m is None or m.status != 'broodmare':
            w.con.execute("UPDATE mating SET result='流産' WHERE rowid=?", (rowid,))
            continue
        s = w.horses.get(sid)
        if s is None:   # 種牡馬が既に引退している場合は DB から
            s = Horse.from_row(w.con.execute('SELECT * FROM horse WHERE id=?', (sid,)).fetchone())
        f = make_foal(w, s, m, year, late=rnd == 2)
        w.con.execute('UPDATE mating SET foal_id=? WHERE rowid=?', (f.id, rowid))
        foals.append(f)
    return foals


# ---- 入れ替え -----------------------------------------------------------------

def stud_targets(w):
    """種牡馬・繁殖牝馬の目標頭数。"""
    mare_target = w.mare_target
    return max(30, min(260, mare_target // 35)), mare_target


def retire_to_stud(w, retirees, date):
    """引退した馬を、種牡馬・繁殖牝馬・乗馬(引退)に振り分ける。"""
    s_target, m_target = stud_targets(w)
    n_st = len(w.live('stallion'))
    n_mare = len(w.live('broodmare'))
    males = sorted([h for h in retirees if h.sex == '牡'], key=lambda h: -race_merit(h))
    females = sorted([h for h in retirees if h.sex == '牝'], key=lambda h: -(race_merit(h) + w.rng.random() * 300))
    # 種牡馬: 枠に空きがあれば成績上位から。重賞勝ち馬はある程度優先して枠を超えても入れる
    for h in males:
        good = h.g1_wins > 0 or (h.grade_wins >= 2)
        if (n_st < s_target and race_merit(h) > 2500) or (good and n_st < s_target * 1.15):
            h.status = 'stallion'
            h.stud_fee = None
            n_st += 1
            w.event(date, 'stud', f'{h.name}が種牡馬入り', h.id)
        else:
            h.status = 'retired'
        h.dirty = True
    for h in females:
        if n_mare < m_target:
            h.status = 'broodmare'
            # 繁殖牝馬は生産牧場に戻る(なければ規模で選ぶ)
            h.owner_id = h.breeder_id or w.pick_breeder()
            n_mare += 1
        else:
            h.status = 'retired'
        h.dirty = True


def recruit_mares(w, year):
    """繁殖牝馬が目標より少ないとき、最近引退・地方移籍した牝馬(DB上)から補充する。"""
    deficit = w.mare_target - len(w.live('broodmare'))
    if deficit <= 0:
        return 0
    rows = w.con.execute(
        "SELECT * FROM horse WHERE sex='牝' AND status='retired' AND birth_year BETWEEN ? AND ? "
        "AND retire_reason IN ('引退', '地方移籍') ORDER BY earnings DESC, id LIMIT ?",
        (year - 6, year - 2, deficit)).fetchall()
    for r in rows:
        h = Horse.from_row(r)
        h.status = 'broodmare'
        h.owner_id = h.breeder_id or w.pick_breeder()
        h.dirty = True
        w.horses[h.id] = h
    return len(rows)


def cull_breeding_stock(w, year, date):
    """高齢・不振の繁殖馬を引退させる(種牡馬は STALLION_RETIRE_AGE 歳、繁殖牝馬は MARE_RETIRE_AGE 歳を過ぎたら一律に)。"""
    rng = w.rng
    s_target, m_target = stud_targets(w)
    for s in w.live('stallion'):
        age = s.age(year)
        if age >= STALLION_RETIRE_AGE or (age >= 12 and (s.stud_fee or 0) <= 30 and rng.random() < 0.25):
            s.status = 'retired'
            s.retire_reason = '種牡馬引退'
            s.dirty = True
    mares = w.live('broodmare')
    for m in mares:
        if m.age(year) > MARE_RETIRE_AGE:
            m.status = 'retired'
            m.retire_reason = '繁殖引退'
            m.dirty = True
    mares = w.live('broodmare')
    if len(mares) > m_target:
        mares.sort(key=lambda m: mare_score(w, m) + rng.random() * 0.5)
        for m in mares[:len(mares) - m_target]:
            m.status = 'retired'
            m.retire_reason = '繁殖引退'
            m.dirty = True
