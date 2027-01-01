"""お気に入りの馬: 見る側が目印を付けるだけで、世界の進行には影響しない。セーブごとに持つ。"""
from .api import STATUS_NAME, _nm
from .core import UserError


def ids(w):
    return [r[0] for r in w.con.execute('SELECT horse_id FROM favorite ORDER BY horse_id')]


def has(w, hid):
    return bool(w.con.execute('SELECT 1 FROM favorite WHERE horse_id = ?', (hid,)).fetchone())


def add(w, hid):
    hid = int(hid)
    if not w.con.execute('SELECT 1 FROM horse WHERE id = ?', (hid,)).fetchone():
        raise UserError('馬が見つかりません')
    w.con.execute('INSERT OR IGNORE INTO favorite(horse_id) VALUES (?)', (hid,))


def remove(w, hid):
    w.con.execute('DELETE FROM favorite WHERE horse_id = ?', (int(hid),))


def _last_race(w, hid):
    r = w.con.execute('SELECT c.id, c.date, c.name, c.grade, r.finish, r.status FROM result r '
                      'JOIN race c ON c.id = r.race_id WHERE r.horse_id = ? ORDER BY c.date DESC LIMIT 1',
                      (hid,)).fetchone()
    return r and dict(race_id=r['id'], date=r['date'], **_nm(r['name']), grade=r['grade'],
                      finish=r['finish'], status=r['status'])


def page(w):
    """一覧。獲得賞金の多い順。"""
    rows = w.con.execute(
        'SELECT h.id, h.sex, h.birth_year, h.status, h.sire_id, h.dam_id, h.starts, h.wins, h.grade_wins, '
        'h.g1_wins, h.earnings FROM favorite f JOIN horse h ON h.id = f.horse_id '
        'ORDER BY h.earnings DESC, h.id').fetchall()
    return [dict(id=r['id'], name=w.name_of(r['id']), sex=r['sex'], birth_year=r['birth_year'],
                 age=w.year - r['birth_year'] if r['status'] in ('foal', 'racing', 'stallion', 'broodmare') else None,
                 status=STATUS_NAME.get(r['status'], r['status']),
                 sire_id=r['sire_id'], sire=w.name_of(r['sire_id']) if r['sire_id'] else '',
                 dam_id=r['dam_id'], dam=w.name_of(r['dam_id']) if r['dam_id'] else '',
                 starts=r['starts'], wins=r['wins'], graded=r['grade_wins'], g1=r['g1_wins'],
                 earnings=r['earnings'], last=_last_race(w, r['id']))
            for r in rows]
