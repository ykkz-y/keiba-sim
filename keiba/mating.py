"""配合: 牧場の種牡馬の予約、種付けと再種付け。

1年の流れ
- 1週目: 牧場が種牡馬を予約する(mating_plan)
- MATING_WEEK(3月上旬): 最初の種付け
- REMATE_WEEK(4月中旬): 不受胎だった牝馬に、同じ種牡馬で再種付け
- 再種付けで受胎した仔は遅生まれ(2歳のうちは少し不利)
"""
from . import breeding, db

MATING_WEEK = 10
REMATE_WEEK = 15
LATE_ADJ = -0.5          # 遅生まれの2歳の能力の補正


def book(w, year):
    """牧場の予約を作る。"""
    w.con.execute('DELETE FROM mating_plan WHERE year=?', (year,))
    w.con.executemany('INSERT OR REPLACE INTO mating_plan(year, mare_id, stallion_id, round) VALUES (?,?,?,1)',
                      [(year, m.id, s.id) for m, s in breeding.plan_matings(w, year)])
    db.set_meta(w.con, f'mating_booked_{year}', 1)
    w.con.commit()


def _execute(w, year, rnd):
    """予約どおりに種付けする。最初の種付けで不受胎なら、再種付けの予定を入れる。"""
    pairs = []
    for mid, sid in w.con.execute('SELECT mare_id, stallion_id FROM mating_plan WHERE year=? AND round=?',
                                  (year, rnd)).fetchall():
        m, s = w.horses.get(mid), w.horses.get(sid)
        if m is None or s is None or m.status != 'broodmare' or s.status != 'stallion':
            continue
        pairs.append((m, s))
    res = breeding.do_matings(w, year, pairs, rnd)
    if rnd == 1:
        w.con.executemany('INSERT OR REPLACE INTO mating_plan(year, mare_id, stallion_id, round) VALUES (?,?,?,2)',
                          [(year, m.id, s.id) for m, s, ok in res if not ok])
    w.con.commit()


def weekly(w, wk):
    """週の終わりの配合の処理(season.finish_week から)。"""
    y = w.year
    if wk <= MATING_WEEK and not db.get_meta(w.con, f'mating_booked_{y}'):
        book(w, y)
    if wk == MATING_WEEK:
        _execute(w, y, 1)
    elif wk == REMATE_WEEK:
        _execute(w, y, 2)
        w.con.execute('DELETE FROM mating_plan WHERE year<=?', (y,))
        w.con.commit()
