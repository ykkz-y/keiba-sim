"""セリ(セレクト・サマー・オータム・繁殖牝馬)と、馬体の印象。

- 年明けに、その年の1歳馬と当歳馬の一部をセリの上場予定にする(残りの1歳馬は年明けに馬主が決まる)。
- セリの週に、馬主・牧場の値付けで落札者と価格を決める。届かなければ主取り。
- オータムセールのあと、まだ馬主のいない1歳馬は庭先で売れる(2歳の登録に間に合わせる)。
- 値段と馬体の印象は、馬ごとに決まった見立て(乱数の流れを乱さない)で出す。
金額はすべて万円。
"""
import hashlib
import math
import random

from . import genetics, program

SALES = {   # key: (週, 名前, 対象)
    'select': (28, 'セレクトセール', ('当歳', '1歳')),
    'summer': (34, 'サマーセール', ('1歳',)),
    'autumn': (41, 'オータムセール', ('1歳',)),
    'mare': (50, '繁殖牝馬セール', ('繁殖',)),
}
LOTS = {('select', '1歳'): 250, ('select', '当歳'): 230, ('summer', '1歳'): 1200, ('autumn', '1歳'): 600,
        ('mare', '繁殖'): 150}
ASSIGN_WEEK = 42      # オータムセールの後、残った1歳馬に馬主を決める
MARE_LOTS_WEEK = 43   # 繁殖牝馬セールの上場馬を決める


def setup(con):
    con.execute('CREATE TABLE IF NOT EXISTS sale_lot (id INTEGER PRIMARY KEY, year INTEGER, sale TEXT, '
                'session TEXT, lot INTEGER, horse_id INTEGER, seller_id INTEGER, est INTEGER, '
                'price INTEGER, buyer_id INTEGER, status TEXT)')
    con.execute('CREATE INDEX IF NOT EXISTS ix_sale_lot_horse ON sale_lot(horse_id)')
    con.execute('CREATE INDEX IF NOT EXISTS ix_sale_lot_sale ON sale_lot(year, sale)')


# ---- 見立て(乱数の流れを乱さない、馬ごとに決まったぶれ) ----------------------------------

def _u(w, hid, key):
    d = hashlib.md5(f'{w.seed}:{hid}:mk:{key}'.encode()).digest()
    return (sum(b / 255 for b in d[:4]) - 2) * 1.7   # 平均0・標準偏差1くらい


def _looks(w, h):
    surf = '芝' if h.pot['turf'] >= h.pot['dirt'] else 'ダ'
    return (genetics.rating(h.pot, None, surf, h.pot['dist']) - 50) / 10 + _u(w, h.id, 'looks') * 0.8


def market_value(w, h):
    """相場(万円)。当歳・1歳は父の種付け料と馬体の見栄え、繁殖牝馬は成績・血統・お腹の仔から。"""
    if h.status == 'broodmare':
        return mare_value(w, h)
    sire = w.horses.get(h.sire_id)
    fee = sire.stud_fee if sire and sire.stud_fee else 50
    v = fee * 2.2 * math.exp(0.35 * _looks(w, h)) + 300
    if w.year - h.birth_year == 0:
        v *= 0.85   # 当歳は先が読みにくいぶん安め
    return int(round(v, -1))


def mare_value(w, m):
    from . import breeding
    age = w.year - m.birth_year
    v = 300 + m.earnings * 0.12 + m.grade_wins * 800 + m.g1_wins * 5000
    v += 400 * max(0, breeding.mare_score(w, m) - 1)
    r = w.con.execute("SELECT stallion_id FROM mating WHERE mare_id=? AND year=? AND result='受胎'",
                      (m.id, w.year)).fetchone()
    if r:   # 受胎していれば、お腹の仔の父の種付け料ぶん高い
        s = w.horses.get(r[0])
        v += 0.8 * (s.stud_fee if s and s.stud_fee else 50)
    v *= max(0.25, 1.2 - max(0, age - 6) * 0.1)
    return int(round(max(100, v), -1))


def in_foal(w, m):
    r = w.con.execute("SELECT stallion_id FROM mating WHERE mare_id=? AND year=? AND result='受胎'",
                      (m.id, w.year)).fetchone()
    return r[0] if r else None


_GRADES = ((1.6, 'S'), (0.9, 'A'), (0.2, 'B'), (-0.6, 'C'))


def impression(w, h):
    """馬体の印象(見栄えと、脚元・気性・成長・体型の評判)。当たり外れがある。"""
    surf = '芝' if h.pot['turf'] >= h.pot['dirt'] else 'ダ'
    lk = (genetics.rating(h.pot, None, surf, h.pot['dist']) - 50) / 10 + _u(w, h.id, 'looks') * 0.8
    grade = next((g for t, g in _GRADES if lk >= t), 'D')
    p = h.pot
    notes = []
    hv = p['health'] + _u(w, h.id, 'health') * 8
    notes.append('脚元しっかり' if hv >= 60 else '脚元にやや不安' if hv < 45 else '')
    tv = p['temper'] + _u(w, h.id, 'temper') * 8
    notes.append('気性が素直' if tv >= 62 else 'うるさい面がある' if tv < 42 else '')
    gv = p['growth'] + _u(w, h.id, 'growth') * 10
    notes.append(genetics.growth_type(gv) + 'っぽい')
    dv = p['dist'] + _u(w, h.id, 'dist') * 300
    notes.append('短距離向きの体型' if dv < 1500 else '長距離向きの体型' if dv > 2300 else '')
    return dict(grade=grade, notes=[n for n in notes if n])


# ---- 上場馬を決める ---------------------------------------------------------------

def _add_lot(w, year, sale, session, h, seller_id):
    est = market_value(w, h)
    lot = w.con.execute('SELECT COUNT(*) FROM sale_lot WHERE year=? AND sale=?', (year, sale)).fetchone()[0] + 1
    w.con.execute('INSERT INTO sale_lot(year, sale, session, lot, horse_id, seller_id, est, status) '
                  "VALUES (?,?,?,?,?,?,?,'entry')", (year, sale, session, lot, h.id, seller_id, est))


def new_year(w, y, yearlings):
    """年明け: 1歳馬と当歳馬の一部をセリの上場予定にし、残りの1歳馬(馬主を決める馬)を返す。"""
    setup(w.con)
    sellable = [h for h in yearlings if h.owner_id is None]
    rest = [h for h in yearlings if h not in set(sellable)]
    sellable.sort(key=lambda h: -market_value(w, h))
    rng = random.Random((w.seed or 0) * 7919 + y)
    picked = set()
    # 上物はセレクト、次はサマー、その次はオータム(上場しない生産者もいる)
    i = 0
    for sale in ('select', 'summer', 'autumn'):
        n = LOTS[(sale, '1歳')]
        got = 0
        while got < n and i < len(sellable):
            h = sellable[i]
            i += 1
            if rng.random() < 0.75:
                _add_lot(w, y, sale, '1歳', h, h.breeder_id)
                picked.add(h.id)
                got += 1
    # セレクトの当歳
    foals = [h for h in w.horses.values() if h.birth_year == y and h.status == 'foal' and h.owner_id is None
             and not h.country]
    foals.sort(key=lambda h: -market_value(w, h))
    got = 0
    for h in foals:
        if got >= LOTS[('select', '当歳')]:
            break
        if rng.random() < 0.75:
            _add_lot(w, y, 'select', '当歳', h, h.breeder_id)
            got += 1
    return rest + [h for h in sellable if h.id not in picked]


def mare_lots(w, y):
    """繁殖牝馬セールの上場馬(牧場どうしの入れ替え)。"""
    rng = random.Random((w.seed or 0) * 104729 + y)
    mares = [m for m in w.live('broodmare') if 4 <= m.age(y) <= 15]
    for m in rng.sample(mares, min(LOTS[('mare', '繁殖')], len(mares))):
        _add_lot(w, y, 'mare', '繁殖', m, m.owner_id)


# ---- セリを行う ---------------------------------------------------------------------

def _round_price(p):
    return int(round(p, -1)) if p < 2000 else int(round(p, -2))


def _buyer(w, rng, price, breeder=False):
    if breeder:
        bs = w.people_of('breeder')
        return rng.choices(bs, weights=[b.scale for b in bs])[0]
    owners = w.people_of('owner')
    if price >= 3000:   # 高い馬は大馬主が買いやすい
        big = [p for p in owners if p.prefix]
        return rng.choices(big, weights=[p.scale * (1 + p.skill / 50) for p in big])[0]
    return rng.choices(owners, weights=[p.scale for p in owners])[0]


def _yen_text(man):
    return f'{man // 10000}億{man % 10000}万円' if man >= 10000 else f'{man}万円'


def run_sale(w, key):
    """セリを行う。"""
    setup(w.con)
    y = w.year
    wk, name, _s = SALES[key]
    rng = random.Random((w.seed or 0) * 31337 + y * 10 + wk)
    date = program.week_saturday(y, wk).isoformat()
    for lot in w.con.execute("SELECT * FROM sale_lot WHERE year=? AND sale=? AND status='entry' ORDER BY lot",
                             (y, key)).fetchall():
        h = w.horses.get(lot['horse_id'])
        mare = lot['session'] == '繁殖'
        if h is None or h.status != ('broodmare' if mare else 'foal') or (not mare and h.owner_id is not None):
            w.con.execute("UPDATE sale_lot SET status='withdrawn' WHERE id=?", (lot['id'],))
            continue
        est = lot['est'] or market_value(w, h)
        top = est * math.exp(rng.gauss(0, 0.35))            # いちばん欲しがる買い手の上限
        second = top * rng.uniform(0.55, 0.95)              # 2番手の上限
        reserve = est * 0.45                                # 売り手の最低価格(届かなければ主取り)
        if top < reserve:
            w.con.execute("UPDATE sale_lot SET status='unsold' WHERE id=?", (lot['id'],))
            continue
        price = _round_price(max(reserve, min(top, second)))
        h.owner_id = _buyer(w, rng, price, breeder=mare).id
        h.value = price
        h.dirty = True
        w.con.execute("UPDATE sale_lot SET status='sold', price=?, buyer_id=? WHERE id=?", (price, h.owner_id, lot['id']))
    sold = w.con.execute("SELECT COUNT(*), AVG(price), MAX(price) FROM sale_lot WHERE year=? AND sale=? AND status='sold'",
                         (y, key)).fetchone()
    if sold[0]:
        w.event(date, 'sale', f'{y}年{name}: {sold[0]}頭が落札 平均{_yen_text(int(sold[1]))} 最高{_yen_text(sold[2])}')


def weekly(w, wk):
    """週の終わり: セリ・馬主の決まっていない1歳馬の庭先売却・繁殖牝馬セールの上場。"""
    for key, (swk, _n, _s) in SALES.items():
        if wk == swk:
            run_sale(w, key)
    if wk == ASSIGN_WEEK:
        from . import lifecycle
        left = [h for h in w.horses.values() if h.status == 'foal' and h.birth_year == w.year - 1
                and h.owner_id is None and not h.country]
        lifecycle.assign_owners(w, left)
    if wk == MARE_LOTS_WEEK:
        mare_lots(w, w.year)


# ---- 画面用 -----------------------------------------------------------------------

def horse_card(w, h):
    from . import breeding
    dam = h.dam_id
    ds = w.parents(dam)[0] if dam else None
    d = dict(id=h.id, name=w.name_of(h.id), sex=h.sex, age=w.year - h.birth_year, sire_id=h.sire_id,
             sire=w.name_of(h.sire_id) if h.sire_id else '', dam_id=dam, dam=w.name_of(dam) if dam else '',
             damsire_id=ds, damsire=w.name_of(ds) if ds else '', breeder=w.person_name(h.breeder_id),
             impression=impression(w, h), est=market_value(w, h))
    if h.status == 'broodmare':
        s = in_foal(w, h)
        d.update(in_foal=w.name_of(s) if s else None, in_foal_id=s, record=f'{h.starts}戦{h.wins}勝',
                 earnings=h.earnings, score=round(breeding.mare_score(w, h), 2))
    sib = w.con.execute('SELECT COUNT(*), SUM(starts>0), SUM(wins>0), SUM(grade_wins>0), MAX(earnings) FROM horse '
                        'WHERE dam_id=? AND id!=?', (dam, h.id)).fetchone() if dam else None
    if sib:
        d['siblings'] = dict(n=sib[0], runners=sib[1] or 0, winners=sib[2] or 0, graded=sib[3] or 0, best=sib[4] or 0)
    return d


def catalog(w, year, key, q):
    setup(w.con)
    rows = w.con.execute('SELECT * FROM sale_lot WHERE year=? AND sale=? ORDER BY lot', (year, key)).fetchall()
    sex = q.get('sex')
    sire = (q.get('sire') or '').strip()
    session = q.get('session')
    out = []
    for r in rows:
        h = w.horses.get(r['horse_id'])
        if sex and (h is None or h.sex != sex):
            continue
        if session and r['session'] != session:
            continue
        if sire and (h is None or sire not in w.name_of(h.sire_id)):
            continue
        if h is not None and r['status'] == 'entry':
            d = horse_card(w, h)
        else:
            hp = w.parents(r['horse_id'])
            d = dict(id=r['horse_id'], name=w.name_of(r['horse_id']), sire_id=hp[0],
                     sire=w.name_of(hp[0]) if hp[0] else '', dam_id=hp[1], dam=w.name_of(hp[1]) if hp[1] else '')
        d.update(lot_id=r['id'], lot=r['lot'], session=r['session'], status=r['status'], price=r['price'],
                 buyer=w.person_name(r['buyer_id']) if r['buyer_id'] else '', est=r['est'],
                 seller=w.person_name(r['seller_id']))
        out.append(d)
    wk, name, sessions = SALES[key]
    sold = [d for d in out if d['status'] == 'sold']
    return dict(year=year, key=key, name=name, week=wk, date=program.week_saturday(year, wk).isoformat(),
                done=(year, wk) < (w.year, w.week) or year < w.year, lots=out,
                summary=dict(n=len(out), sold=len(sold), avg=int(sum(d['price'] for d in sold) / len(sold)) if sold else 0,
                             max=max((d['price'] for d in sold), default=0)))


def sales_list(w):
    setup(w.con)
    out = []
    for r in w.con.execute("SELECT year, sale, COUNT(*) n, SUM(status='sold') s, AVG(CASE WHEN status='sold' THEN price END) a, "
                           "MAX(price) m FROM sale_lot GROUP BY year, sale ORDER BY year DESC"):
        wk, name, _s = SALES[r['sale']]
        out.append(dict(year=r['year'], key=r['sale'], name=name, week=wk, n=r['n'], sold=r['s'] or 0,
                        avg=int(r['a'] or 0), max=r['m'] or 0,
                        done=(r['year'], wk) < (w.year, w.week) or r['year'] < w.year))
    out.sort(key=lambda x: (-x['year'], x['week']))
    return out


def sale_history(w, hid):
    if not w.con.execute("SELECT name FROM sqlite_master WHERE name='sale_lot'").fetchone():
        return []
    out = []
    for r in w.con.execute("SELECT year, sale, session, status, price, buyer_id FROM sale_lot WHERE horse_id=? "
                           "AND status IN ('sold', 'unsold') ORDER BY year", (hid,)):
        out.append(dict(year=r['year'], key=r['sale'], name=SALES[r['sale']][1], session=r['session'], status=r['status'],
                        price=r['price'], buyer=w.person_name(r['buyer_id']) if r['buyer_id'] else ''))
    return out
