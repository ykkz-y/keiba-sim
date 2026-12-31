"""画面向け: リーディング・JRA賞・記録。"""
from . import awards, courses, racedata

LEADING_KINDS = {
    'sire': ('種牡馬', 'h.sire_id', 'earn'),
    'bms': ('母父', 'd.sire_id', 'earn'),
    'jockey': ('騎手', 'r.jockey_id', 'wins'),
    'trainer': ('調教師', 'r.trainer_id', 'wins'),
    'owner': ('馬主', 'r.owner_id', 'earn'),
    'breeder': ('生産者', 'h.breeder_id', 'earn'),
}


def race_years(w):
    return [r[0] for r in w.con.execute('SELECT DISTINCT year FROM race ORDER BY year DESC')]


def leading(w, kind, year=None, limit=100):
    label, col, order = LEADING_KINDS[kind]
    jra = "c.venue IN (" + ','.join(f"'{v}'" for v in courses.VENUES) + ")"   # リーディングは JRA のレースだけ
    where = f'WHERE c.year=? AND {jra}' if year else f'WHERE {jra}'
    args = (year,) if year else ()
    join_d = 'JOIN horse d ON d.id=h.dam_id' if kind == 'bms' else ''
    q = (f"SELECT {col} AS id, COUNT(*) starts, SUM(r.finish=1) wins, SUM(r.finish=2) seconds, "
         f"SUM(r.finish=3) thirds, SUM(r.prize) earn, COUNT(DISTINCT r.horse_id) runners, "
         f"COUNT(DISTINCT CASE WHEN r.finish=1 THEN r.horse_id END) winners, "
         f"SUM(r.finish=1 AND c.grade IN {racedata.GRADED_SQL}) gwins, SUM(r.finish=1 AND c.grade IN {racedata.G1_SQL}) g1 "
         f"FROM result r JOIN race c ON c.id=r.race_id JOIN horse h ON h.id=r.horse_id {join_d} {where} "
         f"GROUP BY {col} HAVING {col} IS NOT NULL ORDER BY {order} DESC, earn DESC LIMIT ?")
    rows = w.con.execute(q, args + (limit,)).fetchall()
    horse_kind = kind in ('sire', 'bms')
    out = []
    for i, r in enumerate(rows):
        if horse_kind:
            name = w.name_of(r['id'])
        else:
            name = w.person_name(r['id']) or '?'
        st = r['starts']
        out.append(dict(rank=i + 1, id=r['id'], name=name, starts=st, wins=r['wins'], seconds=r['seconds'],
                        thirds=r['thirds'], earn=r['earn'] or 0, runners=r['runners'], winners=r['winners'],
                        gwins=r['gwins'] or 0, g1=r['g1'] or 0,
                        win_rate=round(r['wins'] / st * 100, 1) if st else 0,
                        top3_rate=round((r['wins'] + r['seconds'] + r['thirds']) / st * 100, 1) if st else 0))
    if horse_kind and out:   # 代表産駒(その期間に最も稼いだ馬)
        ids = [x['id'] for x in out[:50]]
        cond = ('AND' if where else 'WHERE') + f" {col} IN ({','.join('?' * len(ids))})"
        q2 = (f"SELECT {col} AS id, r.horse_id, SUM(r.prize) e FROM result r JOIN race c ON c.id=r.race_id "
              f"JOIN horse h ON h.id=r.horse_id {join_d} {where} {cond} GROUP BY {col}, r.horse_id")
        best = {}
        for r in w.con.execute(q2, args + tuple(ids)):
            if r['id'] not in best or r['e'] > best[r['id']][1]:
                best[r['id']] = (r['horse_id'], r['e'])
        for x in out:
            if x['id'] in best:
                x['top_id'] = best[x['id']][0]
                x['top'] = w.name_of(best[x['id']][0])
    return dict(kind=kind, label=label, year=year, years=race_years(w), rows=out)


def awards_of(w, year=None):
    done = {r[0] for r in w.con.execute('SELECT DISTINCT year FROM award')}
    for y in race_years(w):   # 未計算の終わった年(古いセーブなど)はその場で計算する
        if y not in done and (y < w.year or (y == w.year and w.week == 0)):
            awards.compute(w.con, y)
    w.con.commit()
    by_year = {}
    for r in w.con.execute('SELECT year, category, horse_id, score FROM award'):
        by_year.setdefault(r['year'], {})[r['category']] = dict(id=r['horse_id'], name=w.name_of(r['horse_id']),
                                                               score=r['score'])
    years = sorted(by_year, reverse=True)
    if year is None and years:
        year = years[0]
    detail = []
    for cat in awards.CATEGORIES:
        a = by_year.get(year, {}).get(cat)
        if not a:
            continue
        wins = [dict(name=racedata.short_name(x[0]), grade=x[1], race_id=x[2]) for x in w.con.execute(
            "SELECT c.name, c.grade, c.id FROM result r JOIN race c ON c.id=r.race_id WHERE r.horse_id=? "
            f"AND c.year=? AND r.finish=1 AND c.grade IN {racedata.GRADED_SQL} ORDER BY c.date", (a['id'], year))]
        h = w.con.execute('SELECT sex, birth_year, sire_id FROM horse WHERE id=?', (a['id'],)).fetchone()
        detail.append(dict(category=cat, **a, sexage=f"{h['sex']}{year - h['birth_year']}", sire_id=h['sire_id'],
                           sire=w.name_of(h['sire_id']), wins=wins))
    table = [dict(year=y, cells=[by_year[y].get(c) for c in awards.CATEGORIES]) for y in years]
    return dict(year=year, years=years, categories=awards.CATEGORIES, detail=detail, table=table)


def records(w):
    con = w.con
    course = []
    best = {}
    q = ("SELECT c.venue, c.surface, c.distance, r.time, r.horse_id, c.date, c.going, c.id race_id, c.name "
         "FROM result r JOIN race c ON c.id=r.race_id WHERE r.finish=1 AND r.time IS NOT NULL")
    for r in con.execute(q):
        k = (r['venue'], r['surface'], r['distance'])
        if k not in best or r['time'] < best[k]['time']:
            best[k] = dict(r)
    for k in sorted(best, key=lambda k: (courses.ALL_VENUES.index(k[0]) if k[0] in courses.ALL_VENUES else 99, k[1] != '芝', k[2])):
        r = best[k]
        course.append(dict(venue=r['venue'], surface=r['surface'], distance=r['distance'], time=r['time'],
                           horse_id=r['horse_id'], horse=w.name_of(r['horse_id']), date=r['date'],
                           going=r['going'], race_id=r['race_id'], race=racedata.short_name(r['name'])))

    def rank(col):
        rows = con.execute(f'SELECT id, sex, birth_year, sire_id, starts, wins, earnings, g1_wins, grade_wins, '
                           f'prehistory FROM horse WHERE {col}>0 AND country IS NULL ORDER BY {col} DESC, earnings DESC '
                           f'LIMIT 50').fetchall()
        return [dict(id=r['id'], name=w.name_of(r['id']), sex=r['sex'], birth_year=r['birth_year'],
                     sire_id=r['sire_id'], sire=w.name_of(r['sire_id']) if r['sire_id'] else '',
                     starts=r['starts'], wins=r['wins'], earnings=r['earnings'], g1=r['g1_wins'],
                     graded=r['grade_wins'], prehistory=bool(r['prehistory'])) for r in rows]
    return dict(course=course, earnings=rank('earnings'), g1=rank('g1_wins'), wins=rank('wins'))
