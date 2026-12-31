"""地方所属馬: 地方へ移籍した馬のうち、ある程度強い馬は地方で現役を続け、交流重賞に出てくる。

地方での普段のレースは計算せず、交流重賞の成績だけが記録に残る。
"""
from . import breeding, courses, names, race
from .model import Person

POOL_TARGET = 200   # 古いセーブで補充するときの目安頭数
POOL_CAP = 500      # 地方所属馬の上限(これを超えると、より強い馬だけが残る)
MAX_AGE = 9
LOCAL_ADJ = -3.0    # 地方所属馬の実力の割引(調教施設・環境の差)


def ensure_people(w):
    """地方競馬場ごとに調教師・騎手を用意する(なければ作る)。"""
    have = {p.region for p in w.people.values() if p.kind == 'trainer' and p.region in courses.NAR_VENUES}
    rng = w.rng
    for v in courses.NAR_VENUES:
        if v in have:
            continue
        for _ in range(4):
            age = rng.randint(35, 68)
            w.add_person(Person(kind='trainer', name=names.make_person_name(rng), sex='男', birth_year=w.year - age,
                                region=v, skill=round(rng.gauss(48, 8), 1), scale=20, from_year=w.year - age + 35))
        for _ in range(3):
            age = rng.randint(20, 45)
            w.add_person(Person(kind='jockey', name=names.make_person_name(rng), sex='男', birth_year=w.year - age,
                                region=v, skill=round(rng.gauss(48, 9), 1), from_year=w.year - age + 18))


def local_value(w, h):
    """地方(ダート)での力の目安。"""
    return race.core_ability(h, 4.5) + (h.pot['dirt'] - 50) * race.SURFACE_W


def threshold(w, age=4):
    """地方所属で走り続ける力の基準。2・3歳(地方の若駒のレース用)はゆるめ。"""
    return w.par + (6 if age >= 4 else 2)


def transfer(w, h, date, reason='地方移籍'):
    """地方へ移籍する馬を、地方所属で現役続行させるか、記録上の引退にするか決める。"""
    h.retire_reason = reason
    h.retire_date = date
    h.dirty = True
    if reason == '地方移籍' and w.year - h.birth_year <= 6:
        v = local_value(w, h)
        if v >= threshold(w, w.year - h.birth_year):
            pool = w.live('local')
            if len(pool) >= POOL_CAP:
                weakest = min(pool, key=lambda x: x.tmp.get('lv') or local_value(w, x))
                if (weakest.tmp.get('lv') or local_value(w, weakest)) >= v:
                    h.status = 'retired'
                    return False
                weakest.status = 'retired'      # 弱い地方所属馬が引退して入れ替わる
                weakest.retire_reason = '引退'
                weakest.retire_date = date
                weakest.dirty = True
            h.tmp['lv'] = v
            make_local(w, h)
            return True
    h.status = 'retired'
    return False


def make_local(w, h):
    rng = w.rng
    ensure_people(w)
    if not h.name:
        w.set_name(h, names.make_horse_name(rng, w.used_names))
    trainers = [p for p in w.people.values() if p.kind == 'trainer' and p.active and p.region in courses.NAR_VENUES]
    h.status = 'local'
    h.trainer_id = rng.choice(trainers).id
    if h.cls in ('newcomer', 'maiden'):
        h.cls = '1win'
    now = w.year * 60 + max(1, w.week)
    h.ready_at = now + rng.randint(2, 10)
    h.condition = 0.0
    if not h.cur_weight:
        h.cur_weight = int(h.pot['body'] - 10)
    h.dirty = True


def recruit_from_db(w):
    """地方所属馬が少ないとき(古いセーブなど)、過去に地方へ移籍した馬から補充する。"""
    from .model import Horse
    n = len(w.live('local'))
    if n >= POOL_TARGET * 0.5 and any(w.year - h.birth_year == 3 for h in w.live('local')):
        return 0
    rows = w.con.execute("SELECT * FROM horse WHERE status='retired' AND retire_reason='地方移籍' "
                         "AND birth_year BETWEEN ? AND ?", (w.year - 6, w.year - 2)).fetchall()
    cands = []
    for r in rows:
        h = Horse.from_row(r)
        v = local_value(w, h)
        if v >= threshold(w, w.year - h.birth_year):
            cands.append((v, h))
    cands.sort(key=lambda x: -x[0])
    added = 0
    for _v, h in cands[:POOL_TARGET - n]:
        w.horses[h.id] = h
        make_local(w, h)
        h.ready_at = w.year * 60 + max(1, w.week)   # 補充した馬はすぐ出走できる
        added += 1
    return added


def year_end(w, date):
    """地方所属馬の引退(年齢と、ほどほどの確率で)。"""
    rng = w.rng
    out = []
    for h in w.live('local'):
        a = w.year - h.birth_year
        p = 0.12 if a <= 6 else 0.5 if a < MAX_AGE else 1.0
        if h.sex == '牝' and a >= 5:
            p += 0.2
        if rng.random() < p:
            h.retire_reason = '引退'
            h.retire_date = date
            out.append(h)
    if out:
        breeding.retire_to_stud(w, out, date)


def entries(w, r, n, now):
    """交流重賞に出る地方所属馬を n 頭まで選ぶ。"""
    rng = w.rng
    c = courses.course(r['venue'], r['surface'], r['distance'])
    cands = []
    for h in w.live('local'):
        if (h.ready_at or 0) > now:
            continue
        a = w.year - h.birth_year
        if r['age'] == '2' and a != 2 or r['age'] == '3' and a != 3 or r['age'] == '3+' and a < 3 \
                or r['age'] == '4+' and a < 4 or (r['sex'] == '牝' and h.sex != '牝'):
            continue
        age = a + (w.week - 0.5) / 52
        est = race.core_ability(h, age) + race.aptitude(h, c, '良', age) + rng.gauss(0, 2.5)
        cands.append((est, h))
    cands.sort(key=lambda x: -x[0])
    out = []
    for est, h in cands[:n]:
        h.tmp['est'] = est
        out.append(h)
    return out
