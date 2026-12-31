"""顕彰馬: 成績の基準で自動に選び、手動で加えたり外したりできる。

自動の基準(どれか1つを満たす。引退した年の年末に判定。前史の馬は世界を開いたときにまとめて判定):
- G1 を5勝以上(海外の G1 も数える)
- 三冠(皐月賞・日本ダービー・菊花賞 / 桜花賞・オークス・秋華賞を同じ年に)
- 年度代表馬に2回以上
- G1 を4勝以上で、その中に海外の G1 を含む
手動で外した馬は、自動で選び直さない(hall_of_fame.status = 'removed' で残す)。
"""
from collections import defaultdict

from . import courses, db

TRIPLE = ((('皐月賞', '日本ダービー', '菊花賞'), '三冠'), (('桜花賞', 'オークス', '秋華賞'), '牝馬三冠'))
G1_MIN = 5
G1_OVERSEAS_MIN = 4
HOY_MIN = 2
NOT_RETIRED = ('racing', 'foal', 'overseas', 'local')


def setup(con):
    con.execute('CREATE TABLE IF NOT EXISTS hall_of_fame (horse_id INTEGER PRIMARY KEY, year INTEGER, how TEXT, '
                'status TEXT, reasons TEXT, date TEXT)')


def record(w, hid):
    """G1 の勝ち鞍(前史を含む)・年度代表馬の回数・海外 G1 の数・三冠。"""
    wins = [(y, n, v) for y, n, v in w.con.execute(
        "SELECT ra.year, ra.name, ra.venue FROM result r JOIN race ra ON ra.id = r.race_id "
        "WHERE r.horse_id = ? AND r.finish = 1 AND ra.grade = 'G1' ORDER BY ra.date", (hid,))]
    wins += [(y, n, None) for y, n in w.con.execute(
        "SELECT year, race_name FROM history_winner WHERE horse_id = ? AND grade = 'G1' ORDER BY year", (hid,))]
    wins.sort(key=lambda x: x[0])
    hoy = [y for (y,) in w.con.execute("SELECT year FROM award WHERE horse_id = ? AND category = '年度代表馬' ORDER BY year", (hid,))]
    by = defaultdict(set)
    for y, n, _v in wins:
        by[y].add(n)
    triple = [(label, y) for y, names in sorted(by.items()) for races, label in TRIPLE if set(races) <= names]
    overseas = [n for _y, n, v in wins if v in courses.OVERSEAS_VENUES]
    return dict(g1=len(wins), wins=wins, hoy=hoy, triple=triple, overseas=overseas)


def reasons(rec):
    out = []
    if rec['triple']:
        out += [f'{label}({y}年)' for label, y in rec['triple']]
    if rec['g1'] >= G1_MIN:
        out.append(f'G1 {rec["g1"]}勝')
    elif rec['g1'] >= G1_OVERSEAS_MIN and rec['overseas']:
        out.append(f'G1 {rec["g1"]}勝(海外 {"・".join(rec["overseas"])}を含む)')
    if len(rec['hoy']) >= HOY_MIN:
        out.append(f'年度代表馬 {len(rec["hoy"])}回({"・".join(map(str, rec["hoy"]))}年)')
    return out


def _row(w, hid):
    return w.con.execute('SELECT status, how FROM hall_of_fame WHERE horse_id = ?', (hid,)).fetchone()


def _info(w, hid):
    h = w.horses.get(hid)
    if h is not None:
        return h.status, h.retire_date, h.birth_year, h.country, h.origin
    r = w.con.execute('SELECT status, retire_date, birth_year, country, origin FROM horse WHERE id = ?', (hid,)).fetchone()
    return tuple(r) if r else None


def judge(w, hid, year, date, announce=True):
    """自動の基準で判定し、満たせば顕彰馬にする(一度判定した馬・外した馬はそのまま)。"""
    if _row(w, hid):
        return None
    rs = reasons(record(w, hid))
    if not rs:
        return None
    w.con.execute("INSERT INTO hall_of_fame(horse_id, year, how, status, reasons, date) VALUES (?,?,?,?,?,?)",
                  (hid, year, 'auto', 'in', '・'.join(rs), date))
    if announce:
        w.event(date, 'award', f'{w.name_of(hid)}が顕彰馬に選ばれた({"・".join(rs)})', hid)
    return rs


def _candidates(w, where, args=()):
    q = ('SELECT id, retire_date, birth_year FROM horse WHERE (country IS NULL OR country = \'\') AND origin IS NULL '
         f"AND status NOT IN ({','.join('?' * len(NOT_RETIRED))}) AND (g1_wins >= 3 OR id IN "
         "(SELECT horse_id FROM award WHERE category = '年度代表馬')) AND " + where)
    return w.con.execute(q, (*NOT_RETIRED, *args)).fetchall()


def ensure(w):
    """前史の馬と、まだ判定していない引退馬をまとめて判定する(世界を開いたとき、1回だけ)。"""
    setup(w.con)
    if db.get_meta(w.con, 'hof_init'):
        return 0
    w.flush(full=True)
    n = 0
    for hid, rd, by in _candidates(w, '1'):
        y = int(rd[:4]) if rd else by + 5
        if judge(w, hid, y, rd or f'{y}-12-28', announce=False):
            n += 1
    db.set_meta(w.con, 'hof_init', 1)
    w.con.commit()
    return n


def year_end(w, y, date):
    """年末: その年に引退した馬を判定する(season.year_end から。年度代表馬の選出のあと)。"""
    setup(w.con)
    w.flush(full=True)
    out = []
    for hid, _rd, _by in _candidates(w, 'retire_date LIKE ?', (f'{y}-%',)):
        rs = judge(w, hid, y, date)
        if rs:
            out.append((hid, rs))
    w.con.commit()
    return out


# ---- 手動 ------------------------------------------------------------------------------

def add(w, hid, date):
    hid = int(hid)
    info = _info(w, hid)
    if info is None:
        raise ValueError('馬が見つかりません')
    if info[0] in NOT_RETIRED:
        raise ValueError('顕彰馬に加えられるのは引退した馬です')
    setup(w.con)
    row = _row(w, hid)
    if row and row[0] == 'in':
        return f'{w.name_of(hid)}はすでに顕彰馬です'
    rs = reasons(record(w, hid))
    how = 'auto' if row and row[1] == 'auto' else 'manual'
    w.con.execute('INSERT OR REPLACE INTO hall_of_fame(horse_id, year, how, status, reasons, date) VALUES (?,?,?,?,?,?)',
                  (hid, w.year, how, 'in', '・'.join(rs), date))
    w.event(date, 'award', f'{w.name_of(hid)}が顕彰馬に加えられた', hid)
    w.con.commit()
    return f'{w.name_of(hid)}を顕彰馬に加えました'


def remove(w, hid):
    hid = int(hid)
    setup(w.con)
    row = _row(w, hid)
    if not row or row[0] != 'in':
        raise ValueError('顕彰馬ではありません')
    w.con.execute("UPDATE hall_of_fame SET status = 'removed' WHERE horse_id = ?", (hid,))
    w.con.commit()
    return f'{w.name_of(hid)}を顕彰馬から外しました(自動で選び直すことはありません)'


def status_of(w, hid):
    """馬のページ用: dict(in, how, reasons, can_add)。"""
    setup(w.con)
    r = w.con.execute('SELECT status, how, reasons, year FROM hall_of_fame WHERE horse_id = ?', (hid,)).fetchone()
    info = _info(w, hid)
    retired = bool(info and info[0] not in NOT_RETIRED)
    return dict(inducted=bool(r and r[0] == 'in'), removed=bool(r and r[0] == 'removed'), how=r[1] if r else None,
                reasons=r[2] if r else '', year=r[3] if r else None, can_add=retired and not (r and r[0] == 'in'))


# ---- 画面 ------------------------------------------------------------------------------

def page(w):
    setup(w.con)
    rows = w.con.execute('SELECT horse_id, year, how, status, reasons FROM hall_of_fame ORDER BY year, horse_id').fetchall()
    out, removed = [], []
    for hid, year, how, st, rs in rows:
        h = w.con.execute('SELECT sex, birth_year, sire_id, starts, wins, earnings, prehistory FROM horse WHERE id = ?', (hid,)).fetchone()
        if h is None:
            continue
        rec = record(w, hid)
        d = dict(id=hid, name=w.name_of(hid), year=year, how=how, reasons=rs, sex=h[0], birth_year=h[1],
                 sire_id=h[2], sire=w.name_of(h[2]) if h[2] else '', record=f'{h[3]}戦{h[4]}勝', earnings=h[5],
                 prehistory=bool(h[6]), g1=rec['g1'], g1_names=[n for _y, n, _v in rec['wins']])
        (out if st == 'in' else removed).append(d)
    return dict(rows=out, removed=removed, rule=f'G1 {G1_MIN}勝以上 / 三冠・牝馬三冠 / 年度代表馬 {HOY_MIN}回以上 / '
                                                f'海外の G1 を含む G1 {G1_OVERSEAS_MIN}勝以上(引退した年の年末に判定)')
