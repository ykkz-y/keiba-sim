"""画面向け: 馬の詳細検索と、騎手・調教師・馬主・生産者の個別ページ。"""
from . import courses, racedata
from .api import STATUS_NAME

KIND_NAME = {'jockey': '騎手', 'trainer': '調教師', 'owner': '馬主', 'breeder': '生産者'}
# 成績を数えるときの列。生産者は馬の側に持っている
_COL = {'jockey': 'r.jockey_id', 'trainer': 'r.trainer_id', 'owner': 'r.owner_id', 'breeder': 'h.breeder_id'}
# リーディングの並び順(stats.LEADING_KINDS と同じ)
_ORDER = {'jockey': 'wins', 'trainer': 'wins', 'owner': 'earn', 'breeder': 'earn'}
_JRA = "c.venue IN (" + ','.join(f"'{v}'" for v in courses.VENUES) + ")"
_RUNNING = ('racing', 'foal', 'overseas')

def _join_h(kind):
    return 'JOIN horse h ON h.id=r.horse_id' if kind == 'breeder' else ''


def _rank_of(w, kind, year, pid):
    """その年のリーディング順位。終わった年の順位表はセーブに保存して、2回目からは計算しない。"""
    con = w.con
    con.execute('CREATE TABLE IF NOT EXISTS person_rank (kind TEXT, year INTEGER, person_id INTEGER, rank INTEGER, '
                'PRIMARY KEY (kind, year, person_id))')
    done = year < w.year
    if done and con.execute('SELECT 1 FROM person_rank WHERE kind=? AND year=? LIMIT 1', (kind, year)).fetchone():
        r = con.execute('SELECT rank FROM person_rank WHERE kind=? AND year=? AND person_id=?', (kind, year, pid)).fetchone()
        return r[0] if r else None
    col = _COL[kind]
    order = 'wins DESC, earn DESC' if _ORDER[kind] == 'wins' else 'earn DESC, wins DESC'
    # race から引く(result 側の索引を使うと全年の結果をなめてしまう)
    q = (f"SELECT {col} id, SUM(r.finish=1) wins, SUM(r.prize) earn FROM race c CROSS JOIN result r ON r.race_id=c.id "
         f"{_join_h(kind)} WHERE c.year=? AND {_JRA} AND {col} IS NOT NULL GROUP BY {col} ORDER BY {order}")
    ranks = {r['id']: i + 1 for i, r in enumerate(con.execute(q, (year,)))}
    if done:
        con.executemany('INSERT OR REPLACE INTO person_rank VALUES (?, ?, ?, ?)',
                        [(kind, year, i, n) for i, n in ranks.items()] or [(kind, year, 0, 0)])
        con.commit()
    return ranks.get(pid)


def person(w, pid):
    p = w.people.get(pid)
    if p is None:
        row = w.con.execute('SELECT * FROM person WHERE id=?', (pid,)).fetchone()
        if row is None:
            return None
        p = row
        get = row.__getitem__
    else:
        def get(k):
            return getattr(p, k)
    kind = get('kind')
    col = _COL[kind]
    jh = _join_h(kind)
    con = w.con

    info = dict(id=pid, kind=kind, kind_name=KIND_NAME[kind], name=w.person_name(pid) or get('name'), sex=get('sex'),
                age=w.year - get('birth_year') if get('birth_year') else None, region=get('region'),
                prefix=get('prefix'), from_year=get('from_year'), to_year=get('to_year'), active=bool(get('active')),
                intl=_intl_text(get('intl')) if kind in ('owner', 'trainer') else None,
                skill=round(get('skill'), 1) if w.show_all and get('skill') is not None else None,
                foreign=get('region') in ('英', '愛', '仏', '米', '豪', '香'),
                local=get('region') in courses.NAR_VENUES)

    # 年度別成績(JRA のレースだけ。リーディング順位つき)
    q = (f"SELECT c.year, COUNT(*) starts, SUM(r.finish=1) wins, SUM(r.finish=2) seconds, SUM(r.finish=3) thirds, "
         f"SUM(r.prize) earn, SUM(r.finish=1 AND c.grade IN {racedata.GRADED_SQL}) gwins, "
         f"SUM(r.finish=1 AND c.grade IN {racedata.G1_SQL}) g1 "
         f"FROM result r JOIN race c ON c.id=r.race_id {jh} WHERE {col}=? AND {_JRA} GROUP BY c.year ORDER BY c.year DESC")
    years = []
    tot = dict(starts=0, wins=0, seconds=0, thirds=0, earn=0, gwins=0, g1=0)
    for r in con.execute(q, (pid,)):
        d = dict(year=r['year'], starts=r['starts'], wins=r['wins'], seconds=r['seconds'], thirds=r['thirds'],
                 earn=r['earn'] or 0, gwins=r['gwins'] or 0, g1=r['g1'] or 0)
        d['rank'] = _rank_of(w, kind, r['year'], pid)
        for k in tot:
            tot[k] += d[k]
        years.append(d)
    for d in years + [tot]:
        st = d['starts']
        d['win_rate'] = round(d['wins'] / st * 100, 1) if st else 0
        d['top3_rate'] = round((d['wins'] + d['seconds'] + d['thirds']) / st * 100, 1) if st else 0
    info['years'] = years
    info['total'] = tot
    info['titles'] = [d['year'] for d in years if d['rank'] == 1 and d['year'] < w.year]

    # 主な勝ち鞍(重賞。交流・海外も含む)
    q = (f"SELECT c.id, c.date, c.year, c.name, c.grade, c.venue, c.surface, c.distance, r.horse_id, r.jockey_id "
         f"FROM result r JOIN race c ON c.id=r.race_id {jh} WHERE {col}=? AND r.finish=1 "
         f"AND c.grade IN {racedata.GRADED_SQL} ORDER BY c.date DESC")
    wins = []
    for r in con.execute(q, (pid,)):
        wins.append(dict(race_id=r['id'], year=r['year'], date=r['date'], **_nm(r['name']), grade=r['grade'],
                         venue=r['venue'], surface=r['surface'], distance=r['distance'], horse_id=r['horse_id'],
                         horse=w.name_of(r['horse_id']), jockey_id=r['jockey_id'],
                         jockey=w.person_name(r['jockey_id'])))
    if kind != 'jockey':   # 前史の重賞勝ち(明細なし)
        hcol = col.replace('r.', 'h.')
        for r in con.execute(f"SELECT x.year, x.race_name, x.grade, x.horse_id FROM history_winner x "
                             f"JOIN horse h ON h.id=x.horse_id WHERE {hcol}=? ORDER BY x.year DESC", (pid,)):
            wins.append(dict(race_id=None, year=r['year'], date=None, **_nm(r['race_name']), grade=r['grade'],
                             horse_id=r['horse_id'], horse=w.name_of(r['horse_id']), prehistory=True))
    info['graded_wins'] = wins

    # 関わった馬
    if kind == 'jockey':
        q = (f"SELECT r.horse_id, COUNT(*) rides, SUM(r.finish=1) wins, "
             f"SUM(r.finish=1 AND c.grade IN {racedata.GRADED_SQL}) gwins, MIN(c.year) y0, MAX(c.year) y1 "
             f"FROM result r JOIN race c ON c.id=r.race_id WHERE r.jockey_id=? GROUP BY r.horse_id "
             f"ORDER BY gwins DESC, wins DESC, rides DESC LIMIT 100")
        info['rides'] = [dict(horse_id=r['horse_id'], horse=w.name_of(r['horse_id']), rides=r['rides'],
                              wins=r['wins'], gwins=r['gwins'], y0=r['y0'], y1=r['y1']) for r in con.execute(q, (pid,))]
    else:
        hcol = col.split('.')[1]
        cols = 'id, sex, birth_year, status, sire_id, dam_id, starts, wins, seconds, thirds, earnings, grade_wins, g1_wins, prehistory'
        ph = ','.join('?' * len(_RUNNING))
        cur = con.execute(f'SELECT {cols} FROM horse WHERE {hcol}=? AND status IN ({ph}) '
                          f'ORDER BY earnings DESC, birth_year', (pid, *_RUNNING)).fetchall()
        past = con.execute(f'SELECT {cols} FROM horse WHERE {hcol}=? AND status NOT IN ({ph}) '
                           f'ORDER BY g1_wins DESC, grade_wins DESC, earnings DESC LIMIT 100', (pid, *_RUNNING)).fetchall()
        npast = con.execute(f'SELECT COUNT(*) FROM horse WHERE {hcol}=? AND status NOT IN ({ph})',
                            (pid, *_RUNNING)).fetchone()[0]
        info['horses_now'] = [_hrow(w, r) for r in cur]
        info['horses_past'] = [_hrow(w, r) for r in past]
        info['horses_past_total'] = npast

    # JRA賞を取った関係馬(騎手は勝ち鞍の多い主戦騎手として数えない)
    if kind != 'jockey':
        hcol = col.replace('r.', 'h.')
        info['awards'] = [dict(year=r['year'], category=r['category'], horse_id=r['horse_id'],
                               horse=w.name_of(r['horse_id']))
                          for r in con.execute(f'SELECT a.year, a.category, a.horse_id FROM award a '
                                               f'JOIN horse h ON h.id=a.horse_id WHERE {hcol}=? ORDER BY a.year DESC',
                                               (pid,))]
    else:
        info['awards'] = []
    return info


def _intl_text(v):
    if v is None:
        return None
    return '強い' if v >= 0.66 else 'ふつう' if v >= 0.33 else '弱い'


def _nm(name):
    return dict(name=name, full=racedata.formal_name(name), short=racedata.short_name(name))


def _hrow(w, r):
    return dict(id=r['id'], name=w.name_of(r['id']), sex=r['sex'], birth_year=r['birth_year'],
                status=STATUS_NAME.get(r['status'], r['status']), sire_id=r['sire_id'],
                sire=w.name_of(r['sire_id']) if r['sire_id'] else '', dam_id=r['dam_id'],
                dam=w.name_of(r['dam_id']) if r['dam_id'] else '', starts=r['starts'], wins=r['wins'],
                seconds=r['seconds'], thirds=r['thirds'], earnings=r['earnings'], graded=r['grade_wins'],
                g1=r['g1_wins'], prehistory=bool(r['prehistory']))


# ---- 詳細検索 -------------------------------------------------------------------

STATUS_GROUPS = {
    'racing': ('現役', ('racing', 'overseas')),
    'foal': ('育成中', ('foal',)),
    'retired': ('引退(繁殖入りしていない)', ('retired',)),
    'stallion': ('種牡馬', ('stallion', 'f_stallion')),
    'broodmare': ('繁殖牝馬', ('broodmare', 'f_broodmare')),
    'local': ('地方所属', ('local',)),
}
SORTS = {
    'earnings': ('獲得賞金', 'h.earnings DESC'),
    'g1': ('G1勝利数', 'h.g1_wins DESC, h.grade_wins DESC, h.earnings DESC'),
    'graded': ('重賞勝利数', 'h.grade_wins DESC, h.earnings DESC'),
    'wins': ('勝利数', 'h.wins DESC, h.earnings DESC'),
    'new': ('生年(新しい順)', 'h.birth_year DESC, h.earnings DESC'),
    'old': ('生年(古い順)', 'h.birth_year, h.earnings DESC'),
}


def search_options(w):
    """検索画面の選択肢(系統・牝系)。"""
    lines = w.con.execute('SELECT DISTINCT h.line_id id, l.name FROM horse h JOIN horse l ON l.id=h.line_id '
                          "WHERE h.status IN ('stallion', 'f_stallion') OR h.line_id=h.id").fetchall()
    fams = w.con.execute('SELECT id, name FROM family WHERE parent_id IS NULL ORDER BY name').fetchall()
    return dict(lines=sorted(({'id': r['id'], 'name': w.name_of(r['id'])} for r in lines), key=lambda x: x['name']),
                families=[dict(id=r['id'], name=r['name']) for r in fams],
                statuses=[dict(key=k, label=v[0]) for k, v in STATUS_GROUPS.items()],
                sorts=[dict(key=k, label=v[0]) for k, v in SORTS.items()])


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def search(w, q, limit=200):
    """q: 画面から来た条件(文字列の dict)。"""
    where, args, joins = [], [], []

    def like(col, v):
        where.append(f'{col} LIKE ?')
        args.append(f'%{v.strip()}%')

    if q.get('name', '').strip():
        where.append('(h.name LIKE ? OR h.name_en LIKE ?)')
        args += [f"%{q['name'].strip()}%"] * 2
    else:
        where.append('h.name IS NOT NULL')
    if q.get('sex') in ('牡', '牝', '騸'):
        where.append('h.sex=?')
        args.append(q['sex'])
    for key, op in (('by_from', '>='), ('by_to', '<=')):
        v = _int(q.get(key))
        if v is not None:
            where.append(f'h.birth_year{op}?')
            args.append(v)
    sts = [s for s in q.get('status', '').split(',') if s in STATUS_GROUPS]
    if sts:
        vals = [x for s in sts for x in STATUS_GROUPS[s][1]]
        where.append(f"h.status IN ({','.join('?' * len(vals))})")
        args += vals
    region = q.get('region', 'jp')
    if region == 'jp':
        where.append('h.country IS NULL')
    elif region == 'foreign':
        where.append('h.country IS NOT NULL')
    if q.get('sire', '').strip():
        joins.append('JOIN horse s ON s.id=h.sire_id')
        where.append('(s.name LIKE ? OR s.name_en LIKE ?)')
        args += [f"%{q['sire'].strip()}%"] * 2
    if q.get('damsire', '').strip():
        joins.append('JOIN horse dm ON dm.id=h.dam_id JOIN horse ds ON ds.id=dm.sire_id')
        where.append('(ds.name LIKE ? OR ds.name_en LIKE ?)')
        args += [f"%{q['damsire'].strip()}%"] * 2
    if q.get('dam', '').strip():
        joins.append('JOIN horse dd ON dd.id=h.dam_id')
        where.append('(dd.name LIKE ? OR dd.name_en LIKE ?)')
        args += [f"%{q['dam'].strip()}%"] * 2
    v = _int(q.get('line'))
    if v:
        where.append('h.line_id=?')
        args.append(v)
    v = _int(q.get('family'))
    if v:   # 分岐した牝系も含める
        fams = {v}
        while True:
            more = {r[0] for r in w.con.execute(
                f"SELECT id FROM family WHERE parent_id IN ({','.join(map(str, fams))})")} - fams
            if not more:
                break
            fams |= more
        where.append(f"h.family_id IN ({','.join(map(str, fams))})")
    for key, col, mul in (('min_wins', 'h.wins', 1), ('min_graded', 'h.grade_wins', 1), ('min_g1', 'h.g1_wins', 1),
                          ('min_earn', 'h.earnings', 10000)):   # 賞金は億円単位で受け取る
        v = q.get(key)
        try:
            v = float(v) if v not in (None, '') else None
        except ValueError:
            v = None
        if v:
            where.append(f'{col}>=?')
            args.append(v * mul)
    for key, col in (('owner', 'owner_id'), ('trainer', 'trainer_id'), ('breeder', 'breeder_id')):
        name = q.get(key, '').strip()
        if name:
            ids = [p.id for p in w.people.values() if p.kind == key and name in p.name]
            ids += [r[0] for r in w.con.execute('SELECT id FROM person WHERE kind=? AND name LIKE ?', (key, f'%{name}%'))]
            ids = sorted(set(ids)) or [-1]
            where.append(f"h.{col} IN ({','.join(map(str, ids))})")
    order = SORTS.get(q.get('sort'), SORTS['earnings'])[1]
    base = f"FROM horse h {' '.join(joins)} WHERE {' AND '.join(where) or '1'}"
    total = w.con.execute(f'SELECT COUNT(*) {base}', args).fetchone()[0]
    rows = w.con.execute(f'SELECT h.id, h.sex, h.birth_year, h.status, h.sire_id, h.dam_id, h.starts, h.wins, '
                         f'h.seconds, h.thirds, h.earnings, h.grade_wins, h.g1_wins, h.prehistory, h.owner_id, '
                         f'h.trainer_id {base} ORDER BY {order} LIMIT ?', args + [limit]).fetchall()
    out = []
    for r in rows:
        d = _hrow(w, r)
        dam = r['dam_id']
        ds = w.parents(dam)[0] if dam else None
        d.update(damsire_id=ds, damsire=w.name_of(ds) if ds else '',
                 owner_id=r['owner_id'], owner=w.person_name(r['owner_id']),
                 trainer_id=r['trainer_id'],
                 trainer=w.person_name(r['trainer_id']))
        out.append(d)
    return dict(total=total, rows=out, limit=limit)
