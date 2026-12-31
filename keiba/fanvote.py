"""ファン投票: 宝塚記念・有馬記念の出走馬をファンの人気で選ぶ。

- レースの5週前・4週前に中間発表、2週前に最終発表(ニュースと #/fanvote)
- 得票は人気度(G1勝ち・今年の成績・前走・連勝・通算の実績・長く走った馬への愛着)と、馬ごとに決まったばらつきから
- 最終の上位 PRIORITY 頭は優先出走(定員オーバーでも外れない)
- 最終の上位 CALL 頭は、陣営がそのレースを目標にしやすい(順位が上ほど)
"""
import hashlib
import math

from . import program, rotation

RACES = ('宝塚記念', '有馬記念')
STAGES = ((-5, 1, 0.35), (-4, 2, 0.7), (-2, 3, 1.0))   # (レースの何週前, 回, 票の集まり具合)
TOP_VOTES = {'宝塚記念': 230000, '有馬記念': 430000}  # 最終の1位のおおよその票数
PRIORITY = 10       # 優先出走の頭数
CALL = 20           # 陣営が出走を考える頭数
SHOW = 30           # 記録して見せる頭数
STAGE_NAME = {1: '第1回中間発表', 2: '第2回中間発表', 3: '最終結果'}


def _noise(w, key):
    d = hashlib.md5(f'{w.seed}:fan:{key}'.encode()).digest()
    return (sum(b / 255 for b in d[:4]) - 2) * 1.7   # おおよそ平均0・標準偏差1


def _year_stats(w, y):
    """今年の成績(馬ごと): 勝利・重賞勝ち・G1勝ち・最後の着順・連勝。"""
    rows = w.con.execute(
        'SELECT r.horse_id, r.finish, ra.grade, ra.date FROM result r JOIN race ra ON ra.id = r.race_id '
        'WHERE ra.year = ? AND r.finish IS NOT NULL ORDER BY ra.date', (y,)).fetchall()
    st = {}
    for hid, fin, grade, _d in rows:
        s = st.setdefault(hid, dict(wins=0, graded=0, g1=0, last=None, streak=0))
        if fin == 1:
            s['wins'] += 1
            s['streak'] += 1
            if grade in ('G1', 'G2', 'G3', 'JpnI', 'JpnII', 'JpnIII'):
                s['graded'] += 1
            if grade in ('G1', 'JpnI'):
                s['g1'] += 1
        else:
            s['streak'] = 0
        s['last'] = fin
    return st


def popularity(w, h, ys):
    """人気度(大きいほど票が集まる)。"""
    s = ys.get(h.id) or {}
    v = 0.0
    v += 3.0 * s.get('g1', 0) + 1.0 * s.get('graded', 0) + 0.3 * s.get('wins', 0)
    v += 1.5 * min(h.g1_wins or 0, 6) + 0.3 * min(h.grade_wins or 0, 10)
    if s.get('last') == 1:
        v += 1.0
    elif s.get('last') and s['last'] <= 3:
        v += 0.4
    if s.get('streak', 0) >= 3:
        v += 1.0
    v += 0.5 * math.log1p((h.earnings or 0) / 10000)
    if (h.starts or 0) >= 25 and (h.grade_wins or 0):
        v += 0.4   # 長く走った重賞馬への愛着
    v += 0.6 * _noise(w, f'{h.id}:{w.year}')
    return v


def _candidates(w):
    return [h for h in w.live('racing') if not h.country and w.year - h.birth_year >= 3 and (h.starts or 0) > 0]


def _race_of(w, name):
    for r in w.program:
        if r['name'] == name and not r.get('overseas'):
            return r
    return None


def run_stage(w, name, stage, share):
    """投票を集計して記録し、ニュースにする。最終結果なら出走の働きかけもする。"""
    y = w.year
    ys = _year_stats(w, y)
    cands = [(popularity(w, h, ys) + (0.25 * _noise(w, f'{h.id}:{y}:{name}:{stage}') if stage < 3 else 0), h)
             for h in _candidates(w)]
    if not cands:
        return []
    cands.sort(key=lambda x: -x[0])
    top, second = cands[0][0], cands[1][0] if len(cands) > 1 else cands[0][0]
    rows = []
    for i, (sc, h) in enumerate(cands[:SHOW]):
        # 順位で票数のおおよそが決まる(10位で1位の約25%)。抜けた人気の1位は少し上乗せ
        base = (i + 1) ** -0.6 * (1 + 0.12 * min(top - second, 3) if i == 0 else 1)
        votes = int(TOP_VOTES[name] * share * base * (1 + 0.04 * _noise(w, f'v{h.id}:{y}:{stage}')))
        rows.append([h, max(votes, 100)])
    rows.sort(key=lambda x: -x[1])
    w.con.execute('DELETE FROM fan_vote WHERE year=? AND race=? AND stage=?', (y, name, stage))
    w.con.executemany('INSERT INTO fan_vote(year, race, stage, rank, horse_id, votes) VALUES (?,?,?,?,?,?)',
                      [(y, name, stage, i + 1, h.id, v) for i, (h, v) in enumerate(rows)])
    w.con.commit()
    w._fanvote = None
    date = program.week_saturday(y, w.week).isoformat()
    head = '・'.join(f'{i + 1}位 {w.name_of(h.id)}({v:,}票)' for i, (h, v) in enumerate(rows[:3]))
    w.event(date, 'fanvote', f'{name}ファン投票 {STAGE_NAME[stage]}: {head}', rows[0][0].id)
    if stage == 3:
        _call(w, name, rows)
    return rows


FIT_WEEKS = 5      # 休養明けがレースのこの週数あとまでなら、陣営が日程を詰めて間に合わせる(JC→有馬の4週も)


def _fit(w, h, r):
    """休養明けをレースに間に合わせる(間に合わないほど遠ければ False)。"""
    from .season import aw
    race_at = aw(w.year, r['week'])
    if (h.ready_at or 0) - race_at > FIT_WEEKS:
        return False
    if (h.ready_at or 0) > race_at:
        h.ready_at = race_at
        h.dirty = True
    return True


def _want(w, h, r, rank):
    """陣営が出走を考える確率(順位が上ほど、距離が合うほど)。"""
    p = 0.92 if rank <= 5 else 0.75 if rank <= PRIORITY else 0.35
    td = rotation.trainer_dist(w, h)
    if abs(r['distance'] - td) > rotation.band(h) + 200:
        p *= 0.35
    if h.sex == '牝':
        p *= 0.85
    return p


def _call(w, name, rows):
    """最終結果のあと: 上位の馬の陣営は、このレースを目標にしやすい。"""
    r = _race_of(w, name)
    if r is None:
        return
    y = w.year
    target = f"{y}:{r['week']}:{name}"
    for i, (h, _v) in enumerate(rows[:CALL]):
        rank = i + 1
        if h.status != 'racing' or h.injury:
            continue
        if h.target and h.target.split(':', 2)[2] == name:
            continue
        if w.rng.random() < _want(w, h, r, rank) and _fit(w, h, r):
            h.target = target
            h.dirty = True


def weekly(w, wk):
    """週の終わりの処理(season.finish_week から)。"""
    out = []
    for name in RACES:
        r = _race_of(w, name)
        if r is None:
            continue
        for off, stage, share in STAGES:
            if wk == r['week'] + off:
                out.append(run_stage(w, name, stage, share))
    return out


# ---- 優先出走 ------------------------------------------------------------------------------

def _final(w):
    c = getattr(w, '_fanvote', None)
    if c is None or c.get('year') != w.year:
        c = dict(year=w.year)
        for name, hid, rank in w.con.execute('SELECT race, horse_id, rank FROM fan_vote WHERE year=? AND stage=3', (w.year,)):
            c.setdefault(name, {})[hid] = rank
        w._fanvote = c
    return c


def rank_of(w, hid, name):
    return _final(w).get(name, {}).get(hid)


def priority(w, h, r):
    """このレースで優先出走できるか(最終の上位 PRIORITY 頭)。"""
    if r['name'] not in RACES:
        return False
    rk = rank_of(w, h.id, r['name'])
    return bool(rk and rk <= PRIORITY)


# ---- 画面用 --------------------------------------------------------------------------------

def page(w, year=None):
    year = int(year or w.year)
    years = [r[0] for r in w.con.execute('SELECT DISTINCT year FROM fan_vote ORDER BY year DESC')]
    out = []
    for name in RACES:
        stages = {}
        for stage, rank, hid, votes in w.con.execute(
                'SELECT stage, rank, horse_id, votes FROM fan_vote WHERE year=? AND race=? ORDER BY stage, rank', (year, name)):
            stages.setdefault(stage, []).append((rank, hid, votes))
        if not stages:
            continue
        rres = {}
        rid = w.con.execute('SELECT id FROM race WHERE year=? AND name=?', (year, name)).fetchone()
        if rid:
            rres = {h: f for h, f in w.con.execute('SELECT horse_id, finish FROM result WHERE race_id=?', (rid[0],))}
        st_out = []
        for stage in sorted(stages):
            rows = []
            for rank, hid, votes in stages[stage]:
                h = w.horses.get(hid)
                row = w.con.execute('SELECT sex, birth_year, g1_wins, grade_wins, starts, wins FROM horse WHERE id=?', (hid,)).fetchone()
                sex, by = (h.sex, h.birth_year) if h else (row[0], row[1]) if row else ('', year)
                rows.append(dict(rank=rank, id=hid, name=w.name_of(hid), sexage=f'{sex}{year - by}', votes=votes,
                                 g1=(h.g1_wins if h else row[2]) or 0, graded=(h.grade_wins if h else row[3]) or 0,
                                 record=f'{(h.starts if h else row[4]) or 0}戦{(h.wins if h else row[5]) or 0}勝',
                                 ran=hid in rres, finish=rres.get(hid)))
            st_out.append(dict(stage=stage, label=STAGE_NAME[stage], rows=rows))
        out.append(dict(race=name, race_id=rid[0] if rid else None, stages=st_out, priority=PRIORITY))
    return dict(year=year, years=years or [year], races=out)
