"""画面(ブラウザ)向けのデータ取得。すべて dict / list を返し、subject.py の GET から使う。"""
import datetime

from . import codec, genetics, imports, market, program, racedata
from .genetics import TRAITS

CLASS_NAME = {'newcomer': '未出走', 'maiden': '未勝利', '1win': '1勝クラス', '2win': '2勝クラス',
              '3win': '3勝クラス', 'open': 'オープン'}
STATUS_NAME = {'foal': '育成中', 'racing': '現役', 'local': '地方所属', 'overseas': '現役(海外)',
               'f_stallion': '種牡馬(海外)', 'f_broodmare': '繁殖牝馬(海外)', 'retired': '引退', 'stallion': '種牡馬',
               'broodmare': '繁殖牝馬'}


def _date_label(d):
    dt = datetime.date.fromisoformat(d)
    return f'{dt.year}年{dt.month}月{dt.day}日({"月火水木金土日"[dt.weekday()]})'


def current_date(w):
    """どこまで進んだか。"""
    if w.week <= 1:
        if w.con.execute('SELECT 1 FROM race WHERE year=? LIMIT 1', (w.year - 1,)).fetchone():
            return f'{w.year - 1}年の全日程終了'
        return f'{w.year}年 開幕前'
    sat = program.week_saturday(w.year, w.week - 1)
    sun = sat + datetime.timedelta(days=1)
    return f'{w.year}年{sat.month}月{sat.day}日・{sun.day}日の開催まで終了' if sun.month == sat.month else         f'{w.year}年{sat.month}月{sat.day}日・{sun.month}月{sun.day}日の開催まで終了'


def next_date(w):
    y, wk = (w.year, 1) if w.week == 0 else (w.year, w.week)
    if wk > 52:
        y, wk = y + 1, 1
    sat = program.week_saturday(y, wk)
    return f'次は{sat.month}月{sat.day}日の週'


def status(w):
    last = w.con.execute('SELECT MAX(date) FROM race').fetchone()[0]
    return dict(year=w.year, week=w.week, label=current_date(w), next=next_date(w), last_race_date=last,
                show_all=w.show_all, alpha_names=w.alpha_names)


def _nm(name):
    return dict(name=name, full=racedata.formal_name(name), short=racedata.short_name(name))


def _names(w, ids):
    ids = [i for i in set(ids) if i]
    return {i: w.name_of(i) for i in ids}


def _person_names(w, ids):
    return {i: w.person_name(i) for i in set(ids) if i and i in w.people}


def cond_text(c):
    """調子の印。"""
    if c is None:
        return ''
    if c >= 0.45:
        return '絶好調'
    if c >= 0.15:
        return '好調'
    if c > -0.15:
        return '普通'
    if c > -0.45:
        return '不調'
    return '絶不調'


# ---- 開催 ----------------------------------------------------------------------

def calendar(w, year):
    """year 年の開催日一覧。実施済みは DB、未実施は今年の番組から。"""
    days = {}
    for r in w.con.execute("SELECT date, venue, COUNT(*) n, "
                           f"GROUP_CONCAT(CASE WHEN grade IN {racedata.GRADED_SQL} THEN grade || ' ' || name END, '／') g "
                           "FROM race WHERE year=? GROUP BY date, venue ORDER BY date", (year,)):
        days.setdefault(r['date'], {})[r['venue']] = dict(n=r['n'], graded=r['g'] or '', done=True)
    if year == w.year and w.program:
        for r in w.program:
            d = days.setdefault(r['date'], {})
            v = d.get(r['venue'])
            if v and v['done']:
                continue
            if v is None:
                v = d[r['venue']] = dict(n=0, graded='', done=False)
            v['n'] += 1
            if r['grade'] in racedata.GRADED:
                v['graded'] = (v['graded'] + '／' if v['graded'] else '') + f"{r['grade']} {r['name']}"
    years = [r[0] for r in w.con.execute('SELECT DISTINCT year FROM race ORDER BY year')]
    if w.year not in years:
        years.append(w.year)
    out = []
    for d in sorted(days):
        out.append(dict(date=d, label=_date_label(d), venues=[dict(venue=v, **x) for v, x in days[d].items()]))
    return dict(year=year, years=years, days=out)


def day(w, date):
    races = []
    rows = w.con.execute('SELECT * FROM race WHERE date=? ORDER BY venue, race_no', (date,)).fetchall()
    winners = {}
    if rows:
        ids = [r['id'] for r in rows]
        q = f"SELECT race_id, horse_id, time, popularity FROM result WHERE finish=1 AND race_id IN ({','.join('?' * len(ids))})"
        for x in w.con.execute(q, ids):
            winners[x['race_id']] = x
    for r in rows:
        win = winners.get(r['id'])
        races.append(dict(id=r['id'], venue=r['venue'], race_no=r['race_no'], **_nm(r['name']), grade=r['grade'],
                          surface=r['surface'], distance=r['distance'], going=r['going'], field=r['field_size'],
                          winner=dict(id=win['horse_id'], name=w.name_of(win['horse_id']), time=win['time'],
                                      pop=win['popularity']) if win else None, done=True))
    if not rows and w.program:
        for r in w.program:
            if r['date'] == date:
                races.append(dict(id=None, venue=r['venue'], race_no=r['race_no'], **_nm(r['name']), grade=r['grade'],
                                  surface=r['surface'], distance=r['distance'], done=False))
    venues = []
    for r in races:
        if r['venue'] not in venues:
            venues.append(r['venue'])
    return dict(date=date, label=_date_label(date), venues=venues, races=races)


def race(w, race_id):
    r = w.con.execute('SELECT * FROM race WHERE id=?', (race_id,)).fetchone()
    if r is None:
        return None
    res = w.con.execute('SELECT * FROM result WHERE race_id=? ORDER BY COALESCE(finish, 99), number',
                        (race_id,)).fetchall()
    hinfo = {x['id']: x for x in w.con.execute(
        f"SELECT id, sex, birth_year, sire_id, dam_id, origin FROM horse WHERE id IN ({','.join('?' * len(res))})",
        [x['horse_id'] for x in res])}
    pn = _person_names(w, [x['jockey_id'] for x in res] + [x['trainer_id'] for x in res] + [x['owner_id'] for x in res])
    rows = []
    for x in res:
        h = hinfo.get(x['horse_id'])
        sex = h['sex'] if h else ''
        rows.append(dict(finish=x['finish'], status=x['status'], frame=x['frame'], number=x['number'],
                         horse_id=x['horse_id'], horse=w.name_of(x['horse_id']), gai=bool(h and h['origin']),
                         sexage=f"{sex}{r['year'] - h['birth_year']}" if h else '',
                         sire_id=h['sire_id'] if h else None, sire=w.name_of(h['sire_id']) if h else '',
                         impost=x['impost'], jockey_id=x['jockey_id'], jockey=pn.get(x['jockey_id'], ''),
                         time=x['time'], margin=x['margin'], corners=x['corners'], last3f=x['last3f'],
                         odds=x['odds'], pop=x['popularity'], body_weight=x['body_weight'],
                         weight_diff=x['weight_diff'], trainer_id=x['trainer_id'], trainer=pn.get(x['trainer_id'], ''),
                         owner_id=x['owner_id'], owner=pn.get(x['owner_id'], ''), prize=x['prize'],
                         cond=cond_text(x['cond']) if 'cond' in x.keys() else ''))
    laps = [float(v) for v in r['laps'].split(',')] if r['laps'] else []
    first3 = round(sum(laps[:3]), 1) if len(laps) >= 6 else None
    last3 = round(sum(laps[-3:]), 1) if len(laps) >= 6 else None
    same = w.con.execute('SELECT id, race_no FROM race WHERE date=? AND venue=? ORDER BY race_no',
                         (r['date'], r['venue'])).fetchall()
    return dict(id=r['id'], date=r['date'], date_label=_date_label(r['date']), venue=r['venue'], race_no=r['race_no'],
                **_nm(r['name']), grade=r['grade'], cls=r['cls'], surface=r['surface'], distance=r['distance'],
                course=r['course'], age=r['age'], sex=r['sex'], weight_rule=r['weight_rule'], prize=r['prize'],
                going=r['going'], weather=r['weather'], field=r['field_size'], pace=r['pace'], laps=laps,
                first3f=first3, last3f=last3, results=rows,
                same_day=[dict(id=s['id'], race_no=s['race_no']) for s in same])


def graded_history(w, name):
    """重賞の歴代勝ち馬(前史+実施分)。"""
    out = []
    for r in w.con.execute('SELECT year, horse_id FROM history_winner WHERE race_name=? ORDER BY year', (name,)):
        out.append(dict(year=r['year'], horse_id=r['horse_id'], horse=w.name_of(r['horse_id']), prehistory=True))
    q = ('SELECT c.id, c.year, c.going, c.field_size, r.horse_id, r.time, r.popularity, r.jockey_id, h.sire_id '
         'FROM race c JOIN result r ON r.race_id=c.id AND r.finish=1 JOIN horse h ON h.id=r.horse_id '
         'WHERE c.name=? ORDER BY c.year')
    for r in w.con.execute(q, (name,)):
        out.append(dict(year=r['year'], race_id=r['id'], horse_id=r['horse_id'], horse=w.name_of(r['horse_id']),
                        time=r['time'], pop=r['popularity'], going=r['going'], field=r['field_size'],
                        jockey_id=r['jockey_id'], jockey=_person_names(w, [r['jockey_id']]).get(r['jockey_id'], ''),
                        sire_id=r['sire_id'], sire=w.name_of(r['sire_id'])))
    for x in out:
        if 'sire' not in x:
            s = w.parents(x['horse_id'])[0]
            x['sire_id'], x['sire'] = s, w.name_of(s)
    info = next((r for r in _named() + racedata.koryu_races() if r['name'] == name), None)
    return dict(**_nm(name), info=info, winners=out[::-1])


def _named():
    from . import racedata
    return racedata.named_races()


def graded_list(w):
    out = [dict(r, full=racedata.formal_name(r['name']), tier=r['grade']) for r in _named()
           if r['grade'] in ('G1', 'G2', 'G3')]
    out += [dict(r, full=racedata.formal_name(r['name']), tier=racedata.tier(r['grade']), koryu=True)
            for r in racedata.koryu_races()]
    return out


# ---- 馬 ---------------------------------------------------------------------

def _horse_row(w, hid):
    h = w.horses.get(hid)
    row = w.con.execute('SELECT * FROM horse WHERE id=?', (hid,)).fetchone()
    return h, row


def horse(w, hid):
    h, row = _horse_row(w, hid)
    if row is None and h is None:
        return None

    def g(k):
        if h is not None:
            return getattr(h, k)
        return row[k]
    year = w.year
    by = g('birth_year')
    sire, dam = g('sire_id'), g('dam_id')
    damsire = w.parents(dam)[0] if dam else None
    fam = w.con.execute('SELECT id, name FROM family WHERE id=?', (g('family_id'),)).fetchone() if g('family_id') else None
    pn = _person_names(w, [g('owner_id'), g('trainer_id'), g('breeder_id')])
    status = g('status')
    age = year - by if status in ('foal', 'racing', 'stallion', 'broodmare') else None
    info = dict(id=hid, name=w.name_of(hid), named=bool(g('name')), sex=g('sex'), birth_year=by, age=age,
                color=g('color'), status=STATUS_NAME.get(status, status), status_key=status,
                retire_reason=g('retire_reason'), retire_date=g('retire_date'), death_year=g('death_year'),
                sire_id=sire, sire=w.name_of(sire) if sire else '', dam_id=dam, dam=w.name_of(dam) if dam else '',
                damsire_id=damsire, damsire=w.name_of(damsire) if damsire else '',
                family_id=fam['id'] if fam else None, family=fam['name'] if fam else '',
                line_id=g('line_id'), line=w.name_of(g('line_id')) if g('line_id') else '',
                owner_id=g('owner_id'), owner=pn.get(g('owner_id'), ''), trainer_id=g('trainer_id'), trainer=pn.get(g('trainer_id'), ''),
                trainer_region=w.people[g('trainer_id')].region if g('trainer_id') in w.people else '',
                breeder_id=g('breeder_id'), breeder=pn.get(g('breeder_id'), ''), cls=CLASS_NAME.get(g('cls'), ''),
                starts=g('starts'), wins=g('wins'), seconds=g('seconds'), thirds=g('thirds'),
                earnings=g('earnings'), grade_wins=g('grade_wins'), g1_wins=g('g1_wins'),
                prehistory=bool(g('prehistory')), stud_fee=g('stud_fee'), inbreed_f=g('inbreed_f'),
                injury=g('injury') if status == 'racing' else None, origin=imports.origin_text(g('origin')))
    from . import favorite, hof
    info['hof'] = hof.status_of(w, hid)
    info['favorite'] = favorite.has(w, hid)
    if w.show_all:
        pot = h.pot if h is not None else codec.unpack_ability(row['ability'])[1]
        info['abilities'] = _abilities(pot, age if age else 4)
    info['sales'] = market.sale_history(w, hid)
    info['career'] = _career(w, hid)
    info['history_wins'] = [dict(year=r[0], race=racedata.formal_name(r[1]), grade=r[2]) for r in w.con.execute(
        'SELECT year, race_name, grade FROM history_winner WHERE horse_id=? ORDER BY year', (hid,))]
    info['pedigree'] = pedigree(w, hid)
    info['crosses'] = _crosses(w, sire, dam) if sire and dam else []
    info['offspring'] = _offspring(w, hid, g('sex'))
    info['siblings'] = _siblings(w, hid, dam)
    return info


def _abilities(pot, age):
    out = []
    for k, (label, mean, _sd, _e) in TRAITS.items():
        v = pot[k]
        if k == 'dist':
            out.append(dict(key=k, label=label, value=f'{int(round(v, -2))}m'))
        elif k == 'growth':
            out.append(dict(key=k, label=label, value=genetics.growth_type(v)))
        elif k == 'body':
            continue
        else:
            out.append(dict(key=k, label=label, value=round(v), rank=_rank(v)))
    return out


def _rank(v):
    for thr, s in ((80, 'S'), (70, 'A'), (62, 'B'), (55, 'C'), (48, 'D'), (40, 'E')):
        if v >= thr:
            return s
    return 'F'


def _career(w, hid):
    q = ('SELECT c.id, c.date, c.venue, c.race_no, c.name, c.grade, c.surface, c.distance, c.going, c.weather, '
         'c.field_size, c.pace, r.frame, r.number, r.odds, r.popularity, r.finish, r.status, r.jockey_id, r.impost, '
         'r.time, r.margin, r.corners, r.last3f, r.body_weight, r.weight_diff, r.prize '
         'FROM result r JOIN race c ON c.id=r.race_id WHERE r.horse_id=? ORDER BY c.date DESC')
    rows = w.con.execute(q, (hid,)).fetchall()
    if not rows:
        return []
    ids = [r['id'] for r in rows]
    other = {}
    qq = (f"SELECT race_id, finish, horse_id, time FROM result WHERE finish IN (1, 2) "
          f"AND race_id IN ({','.join('?' * len(ids))})")
    for x in w.con.execute(qq, ids):
        other.setdefault(x['race_id'], {})[x['finish']] = x
    pn = _person_names(w, [r['jockey_id'] for r in rows])
    out = []
    for r in rows:
        o = other.get(r['id'], {})
        # 勝った場合は2着馬、負けた場合は勝ち馬を表示
        ref = o.get(2) if r['finish'] == 1 else o.get(1)
        out.append(dict(race_id=r['id'], date=r['date'], venue=r['venue'], race_no=r['race_no'], **_nm(r['name']),
                        grade=r['grade'], surface=r['surface'], distance=r['distance'], going=r['going'],
                        weather=r['weather'], field=r['field_size'], frame=r['frame'], number=r['number'],
                        odds=r['odds'], pop=r['popularity'], finish=r['finish'], status=r['status'],
                        jockey_id=r['jockey_id'], jockey=pn.get(r['jockey_id'], ''), impost=r['impost'], time=r['time'], margin=r['margin'],
                        corners=r['corners'], pace=r['pace'], last3f=r['last3f'], body_weight=r['body_weight'],
                        weight_diff=r['weight_diff'], prize=r['prize'],
                        ref_id=ref['horse_id'] if ref else None, ref=w.name_of(ref['horse_id']) if ref else '',
                        ref_diff=round(r['time'] - ref['time'], 1) if ref and r['time'] and ref['time'] else None))
    return out


def pedigree(w, hid, gen=5):
    """5代血統表。[世代][位置] = {id, name}(父系が上)。"""
    out = []
    cur = [hid]
    for _g in range(gen):
        nxt = []
        for x in cur:
            s, d = w.parents(x) if x else (None, None)
            nxt += [s, d]
        out.append([dict(id=x, name=w.name_of(x) if x else '') for x in nxt])
        cur = nxt
    return out


def _crosses(w, sire, dam):
    F, cr = genetics.inbreeding_of_mating(sire, dam, w.parents)
    out = []
    for a, (g1, g2, _f) in cr.items():
        out.append(dict(id=a, name=w.name_of(a), sire_side=g1, dam_side=g2,
                        blood=round(genetics.blood_quantum(g1 + g2), 2)))
    out.sort(key=lambda x: -x['blood'])
    return out


def _offspring(w, hid, sex):
    col = 'dam_id' if sex == '牝' else 'sire_id'
    q = (f'SELECT id, name, sex, birth_year, sire_id, dam_id, starts, wins, earnings, grade_wins, g1_wins, status, '
         f'cls FROM horse WHERE {col}=? ORDER BY birth_year DESC, earnings DESC')
    rows = w.con.execute(q, (hid,)).fetchall()
    if not rows:
        return dict(total=0, list=[])
    best = {}
    ids = [r['id'] for r in rows]
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        q2 = (f"SELECT r.horse_id, c.name, c.grade FROM result r JOIN race c ON c.id=r.race_id WHERE r.finish=1 "
              f"AND c.grade IN {racedata.GRADED_SQL} AND r.horse_id IN ({','.join('?' * len(chunk))}) ORDER BY c.date")
        for x in w.con.execute(q2, chunk):
            best.setdefault(x[0], []).append(f'{racedata.short_name(x[1])}({x[2]})')
    for r in w.con.execute(f"SELECT horse_id, race_name, grade FROM history_winner WHERE horse_id IN "
                           f"(SELECT id FROM horse WHERE {col}=?)", (hid,)):
        best.setdefault(r[0], []).append(f'{racedata.short_name(r[1])}({r[2]})')
    lst = []
    for r in rows:
        mate = r['dam_id'] if sex != '牝' else r['sire_id']
        h = w.horses.get(r['id'])
        lst.append(dict(id=r['id'], name=w.name_of(r['id']), sex=r['sex'], birth_year=r['birth_year'],
                        mate_id=mate, mate=w.name_of(mate),
                        starts=h.starts if h else r['starts'], wins=h.wins if h else r['wins'],
                        earnings=h.earnings if h else r['earnings'],
                        status=STATUS_NAME.get(h.status if h else r['status']), wins_list=best.get(r['id'], [])))
    summary = dict(total=len(rows), runners=sum(1 for x in lst if x['starts']),
                   winners=sum(1 for x in lst if x['wins']), graded=sum(1 for x in lst if x['wins_list']),
                   earnings=sum(x['earnings'] for x in lst))
    return dict(summary=summary, list=lst[:400], total=len(rows))


def _siblings(w, hid, dam):
    if not dam:
        return []
    out = []
    for r in w.con.execute('SELECT id, sex, birth_year, sire_id, starts, wins, earnings, grade_wins FROM horse '
                           'WHERE dam_id=? AND id<>? ORDER BY birth_year', (dam, hid)):
        out.append(dict(id=r['id'], name=w.name_of(r['id']), sex=r['sex'], birth_year=r['birth_year'],
                        sire_id=r['sire_id'], sire=w.name_of(r['sire_id']), starts=r['starts'], wins=r['wins'],
                        earnings=r['earnings'], grade_wins=r['grade_wins']))
    return out


def search(w, q, limit=50):
    q = q.strip()
    if not q:
        return []
    rows = w.con.execute("SELECT id, name, sex, birth_year, status, earnings FROM horse "
                         "WHERE name LIKE ? OR name_en LIKE ? "
                         "ORDER BY (name=? OR name_en=?) DESC, earnings DESC LIMIT ?",
                         (f'%{q}%', f'%{q}%', q, q, limit)).fetchall()
    return [dict(id=r['id'], name=w.name_of(r['id']), sex=r['sex'], birth_year=r['birth_year'],
                 status=STATUS_NAME.get(r['status']), earnings=r['earnings']) for r in rows]


def news(w, limit=60):
    rows = w.con.execute('SELECT date, kind, text, horse_id FROM event ORDER BY id DESC LIMIT ?', (limit,)).fetchall()
    return [dict(date=r['date'], kind=r['kind'], text=r['text'], horse_id=r['horse_id']) for r in rows]


def recent_graded(w, limit=12):
    q = ("SELECT c.id, c.date, c.name, c.grade, c.venue, c.surface, c.distance, r.horse_id, r.time, r.popularity "
         f"FROM race c JOIN result r ON r.race_id=c.id AND r.finish=1 WHERE c.grade IN {racedata.GRADED_SQL} "
         "ORDER BY c.date DESC, c.grade LIMIT ?")
    return [dict(race_id=r['id'], date=r['date'], **_nm(r['name']), grade=r['grade'], venue=r['venue'],
                 surface=r['surface'], distance=r['distance'], horse_id=r['horse_id'],
                 horse=w.name_of(r['horse_id']), time=r['time'], pop=r['popularity'])
            for r in w.con.execute(q, (limit,))]


# ---- 系統図 -----------------------------------------------------------------

def _stallion_ids(w):
    ids = {r[0] for r in w.con.execute('SELECT DISTINCT stallion_id FROM mating')}
    ids |= {r[0] for r in w.con.execute("SELECT id FROM horse WHERE status='stallion' OR (line_id=id)")}
    return ids


def sire_lines(w):
    """サイアーラインの祖ごとの勢力。"""
    stallions = _stallion_ids(w)
    rows = w.con.execute('SELECT id, line_id, status FROM horse WHERE id IN (%s)' % ','.join(map(str, stallions)))
    per = {}
    for r in rows:
        d = per.setdefault(r['line_id'], dict(stallions=0, active=0))
        d['stallions'] += 1
        d['active'] += r['status'] == 'stallion'
    for r in w.con.execute(
            "SELECT line_id, COUNT(*) n, SUM(grade_wins) gw, SUM(g1_wins) g1, "
            "SUM(CASE WHEN status IN ('racing','foal') THEN 1 ELSE 0 END) cur FROM horse GROUP BY line_id"):
        if r['line_id'] in per:
            per[r['line_id']].update(horses=r['n'], graded=r['gw'] or 0, g1=r['g1'] or 0, current=r['cur'] or 0)
    out = []
    for lid, d in per.items():
        if lid is None:
            continue
        p = w.ped.get(lid)
        out.append(dict(id=lid, name=w.name_of(lid), birth_year=p[4] if p else None, **d))
    out.sort(key=lambda x: (-x['active'], -x.get('graded', 0)))
    return out


def sire_line(w, root):
    """root を祖とするサイアーラインの木(種牡馬のみ)。"""
    stallions = _stallion_ids(w)
    rows = w.con.execute('SELECT id, name, birth_year, sire_id, status, g1_wins, grade_wins, earnings, stud_fee '
                         'FROM horse WHERE line_id=? ORDER BY birth_year', (root,)).fetchall()
    prog = {}
    for r in w.con.execute('SELECT sire_id, COUNT(*) n, SUM(grade_wins) gw, SUM(g1_wins) g1, '
                           'SUM(CASE WHEN wins>0 THEN 1 ELSE 0 END) winners FROM horse WHERE line_id=? '
                           'GROUP BY sire_id', (root,)):
        prog[r['sire_id']] = dict(n=r['n'], graded=r['gw'] or 0, g1=r['g1'] or 0, winners=r['winners'] or 0)
    nodes = []
    for r in rows:
        if r['id'] not in stallions:
            continue
        h = w.horses.get(r['id'])
        nodes.append(dict(id=r['id'], name=w.name_of(r['id']), birth_year=r['birth_year'],
                          parent=r['sire_id'] if r['id'] != root else None,
                          status=STATUS_NAME.get(h.status if h else r['status']),
                          active=(h.status if h else r['status']) == 'stallion',
                          g1=r['g1_wins'], graded=r['grade_wins'], fee=h.stud_fee if h else r['stud_fee'],
                          prog=prog.get(r['id'], dict(n=0, graded=0, g1=0, winners=0))))
    return dict(root=root, name=w.name_of(root), nodes=nodes)


def families(w):
    out = []
    q = ("SELECT f.id, f.name, f.root_mare_id, COUNT(h.id) n, "
         "SUM(CASE WHEN h.status='broodmare' THEN 1 ELSE 0 END) mares, SUM(h.grade_wins) gw, SUM(h.g1_wins) g1, "
         "SUM(CASE WHEN h.status IN ('racing','foal') THEN 1 ELSE 0 END) cur "
         "FROM family f LEFT JOIN horse h ON h.family_id=f.id GROUP BY f.id")
    for r in w.con.execute(q):
        out.append(dict(id=r['id'], name=r['name'], root=r['root_mare_id'], horses=r['n'], mares=r['mares'] or 0,
                        graded=r['gw'] or 0, g1=r['g1'] or 0, current=r['cur'] or 0))
    out.sort(key=lambda x: (-x['mares'], -x['graded']))
    return out


def family(w, fid, mode='graded'):
    """牝系図。母→娘の木。mode='graded' は重賞勝ち馬に至る枝だけ、'mares' は繁殖牝馬すべて。"""
    f = w.con.execute('SELECT * FROM family WHERE id=?', (fid,)).fetchone()
    rows = w.con.execute('SELECT id, sex, birth_year, sire_id, dam_id, status, wins, starts, grade_wins, g1_wins '
                         'FROM horse WHERE family_id=? ORDER BY birth_year', (fid,)).fetchall()
    has_child = {r['dam_id'] for r in rows}
    by_id = {r['id']: r for r in rows}
    keep = set()
    for r in rows:
        notable = r['grade_wins'] > 0
        if mode == 'mares':
            notable = notable or (r['sex'] == '牝' and r['id'] in has_child)
        if notable:
            x = r['id']
            while x in by_id and x not in keep:   # 祖先の牝馬までの道をすべて残す
                keep.add(x)
                x = by_id[x]['dam_id']
    keep.add(f['root_mare_id'])
    nodes = []
    for r in rows:
        if r['id'] not in keep:
            continue
        h = w.horses.get(r['id'])
        st = h.status if h else r['status']
        nodes.append(dict(id=r['id'], name=w.name_of(r['id']), sex=r['sex'], birth_year=r['birth_year'],
                          parent=r['dam_id'] if r['id'] != f['root_mare_id'] else None,
                          sire_id=r['sire_id'], sire=w.name_of(r['sire_id']) if r['sire_id'] else '',
                          status=STATUS_NAME.get(st), active=st == 'broodmare',
                          wins=r['wins'], starts=r['starts'], graded=r['grade_wins'], g1=r['g1_wins']))
    return dict(id=fid, name=f['name'], root=f['root_mare_id'], mode=mode, nodes=nodes)


def race_card(w, race_id):
    """競馬新聞: 出走馬全頭の血統と近走5走(このレースより前)。"""
    base = race(w, race_id)
    if base is None:
        return None
    date = base['date']
    rows = []
    by_num = sorted(base['results'], key=lambda x: x['number'])
    for x in by_num:
        hid = x['horse_id']
        dam = w.parents(hid)[1]
        damsire = w.parents(dam)[0] if dam else None
        past = []
        q = ('SELECT c.id, c.date, c.venue, c.name, c.grade, c.surface, c.distance, c.going, c.field_size, r.number, '
             'r.popularity, r.finish, r.status, r.time, r.corners, r.last3f, r.body_weight, r.impost, r.jockey_id '
             'FROM result r JOIN race c ON c.id=r.race_id WHERE r.horse_id=? AND c.date<? ORDER BY c.date DESC LIMIT 5')
        for p in w.con.execute(q, (hid, date)).fetchall():
            ref = w.con.execute('SELECT horse_id, time FROM result WHERE race_id=? AND finish=?',
                                (p['id'], 2 if p['finish'] == 1 else 1)).fetchone()
            diff = round(p['time'] - ref['time'], 1) if ref and p['time'] and ref['time'] else None
            past.append(dict(race_id=p['id'], date=p['date'], venue=p['venue'], short=racedata.short_name(p['name']),
                             grade=p['grade'], surface=p['surface'], distance=p['distance'], going=p['going'],
                             field=p['field_size'], number=p['number'], pop=p['popularity'], finish=p['finish'],
                             status=p['status'], time=p['time'], diff=diff, corners=p['corners'], last3f=p['last3f'],
                             body_weight=p['body_weight'], impost=p['impost'],
                             jockey_id=p['jockey_id'], jockey=_person_names(w, [p['jockey_id']]).get(p['jockey_id'], ''),
                             ref_id=ref['horse_id'] if ref else None, ref=w.name_of(ref['horse_id']) if ref else ''))
        rows.append(dict(x, dam_id=dam, dam=w.name_of(dam) if dam else '', damsire_id=damsire,
                         damsire=w.name_of(damsire) if damsire else '', past=past))
    return dict(base, card=rows)
