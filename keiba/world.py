"""新しい世界(架空)の生成: 人物、祖先馬、ニックス表、そして前史。"""
import time

from . import breeding, db, genetics, names, prehistory
from .model import Horse, Person, World

N_FOUNDER_SIRES = 30
N_FOUNDER_MARES = 100


def _make_people(w, start_year):
    rng = w.rng
    for _ in range(150):
        age = rng.randint(18, 48)
        f = rng.random() < 0.06
        w.add_person(Person(kind='jockey', name=names.make_person_name(rng, f), sex='女' if f else '男',
                            birth_year=start_year - age, region=rng.choice(['美浦', '栗東']),
                            skill=round(rng.gauss(50, 12), 1), from_year=start_year - age + 18))
    for _ in range(190):
        age = rng.randint(35, 69)
        w.add_person(Person(kind='trainer', name=names.make_person_name(rng), sex='男',
                            birth_year=start_year - age, region=rng.choice(['美浦', '栗東']),
                            skill=round(rng.gauss(50, 10), 1), scale=rng.randint(18, 30),
                            from_year=start_year - age + 35))
    prefixes = list(names.CROWN_PREFIXES)
    rng.shuffle(prefixes)
    for i in range(30):   # 大馬主(冠名あり)
        w.add_person(Person(kind='owner', name=_owner_name(rng), prefix=prefixes[i],
                            skill=round(rng.gauss(55, 10), 1), scale=rng.randint(40, 160),
                            money=rng.randint(50000, 500000)))
    for _ in range(370):  # 個人・小規模馬主
        w.add_person(Person(kind='owner', name=_owner_name(rng), skill=round(rng.gauss(45, 10), 1),
                            scale=rng.randint(1, 15), money=rng.randint(2000, 50000)))
    used = set()
    for i in range(310):  # 生産牧場。scale は繁殖牝馬の規模の重み
        big = i < 10
        w.add_person(Person(kind='breeder', name=names.make_farm_name(rng, used),
                            region=rng.choice(names.FARM_PLACES), skill=round(rng.gauss(50, 10), 1),
                            scale=rng.randint(150, 600) if big else rng.randint(5, 50),
                            money=rng.randint(10000, 300000) if big else rng.randint(1000, 20000)))


def _owner_name(rng):
    r = rng.random()
    if r < 0.6:
        return names.make_person_name(rng, rng.random() < 0.1)
    if r < 0.8:
        return '(株)' + rng.choice(names.FARM_WORDS) + rng.choice(['商事', '興産', '企画', 'ホールディングス'])
    return rng.choice(names.FARM_WORDS) + rng.choice(['レーシング', 'サラブレッドクラブ', 'ホースクラブ'])


def _make_founders(w, y0):
    rng = w.rng
    sires = []
    for _ in range(N_FOUNDER_SIRES):
        bv = genetics.founder_bv(rng, quality=1.0)
        by = y0 - rng.randint(9, 15)
        gene = genetics.random_color_gene(rng)
        h = Horse(name=names.make_horse_name(rng, w.used_names), sex='牡', birth_year=by,
                  color=genetics.color_name(gene, rng), color_gene=gene, status='stallion',
                  bv=bv, pot=genetics.potential(rng, bv, '牡'), prehistory=1, cls='open')
        h.hand, h.venue_aff = genetics.birth_extras(rng)
        w.add_horse(h)
        h.line_id = h.id
        _fake_career(rng, h, top=True)
        sires.append(h)
    for _ in range(N_FOUNDER_MARES):
        bv = genetics.founder_bv(rng, quality=0.3)
        by = y0 - rng.randint(12, 17)
        gene = genetics.random_color_gene(rng)
        h = Horse(name=names.make_horse_name(rng, w.used_names), sex='牝', birth_year=by,
                  color=genetics.color_name(gene, rng), color_gene=gene, status='broodmare',
                  bv=bv, pot=genetics.potential(rng, bv, '牝'), prehistory=1, cls='open')
        h.hand, h.venue_aff = genetics.birth_extras(rng)
        w.add_horse(h)
        cur = w.con.execute('INSERT INTO family(root_mare_id, name) VALUES (?, ?)', (h.id, h.name))
        h.family_id = cur.lastrowid
        h.owner_id = h.breeder_id = w.pick_breeder()
        _fake_career(rng, h, top=False)
        # 祖先牝馬の娘たち(祖先種牡馬との間)。家系の数は増やさずに頭数を確保する
        years = rng.sample(range(y0 - 8, y0 - 2), rng.randint(4, 6))
        for dy in sorted(years):
            s = rng.choice([x for x in sires if x.birth_year <= dy - 4])
            dbv = genetics.child_bv(rng, s.bv, h.bv, ([], 0.0))
            gene = genetics.inherit_color_gene(rng, s.color_gene, h.color_gene)
            d = Horse(name=names.make_horse_name(rng, w.used_names), sex='牝', birth_year=dy,
                      color=genetics.color_name(gene, rng), color_gene=gene, sire_id=s.id, dam_id=h.id,
                      family_id=h.family_id, line_id=s.line_id, status='broodmare', inbreed_f=0.0, nick=0.0,
                      bv=dbv, pot=genetics.potential(rng, dbv, '牝'), prehistory=1, cls='open')
            d.hand, d.venue_aff = genetics.birth_extras(rng)
            d.owner_id = d.breeder_id = h.breeder_id
            w.add_horse(d)
            _fake_career(rng, d, top=False)
    # ニックス: 父の系統 × 母父の系統
    rows = []
    for a in sires:
        for b in sires:
            v = rng.gauss(0, 1.0)
            if rng.random() < 0.06:
                v = rng.uniform(4, 6)
            rows.append((a.id, b.id, round(v, 2)))
            w.nicks[(a.id, b.id)] = round(v, 2)
    w.con.executemany('INSERT INTO nick(line_a, line_b, value) VALUES (?,?,?)', rows)


def _fake_career(rng, h, top):
    """祖先馬の競走成績(記録用の簡単なもの)。"""
    if top:
        h.starts = rng.randint(10, 25)
        h.wins = rng.randint(4, min(12, h.starts))
        h.g1_wins = rng.choice([0, 1, 1, 2, 3])
        h.grade_wins = h.g1_wins + rng.randint(0, 4)
        h.earnings = 10000 + h.g1_wins * 15000 + h.grade_wins * 3000 + rng.randint(0, 10000)
    else:
        h.starts = rng.randint(5, 25)
        h.wins = rng.randint(0, min(6, h.starts))
        h.grade_wins = 1 if rng.random() < 0.15 else 0
        h.earnings = h.wins * 900 + h.grade_wins * 3000 + rng.randint(0, 2000)
    h.seconds = rng.randint(0, max(0, h.starts - h.wins) // 2)
    h.thirds = rng.randint(0, max(0, h.starts - h.wins - h.seconds) // 2)


def new_world(path, seed=None, start_year=2026, prehistory_years=30, log=print):
    """新しい世界を作る(架空の祖先から、前史を prehistory_years 年回す)。"""
    w = World(path, seed or 0)
    w.con = db.create(path)
    db.set_meta(w.con, 'start_year', start_year)
    db.set_meta(w.con, 'rating_version', 2)
    db.set_meta(w.con, 'seed', seed)
    y0 = start_year - prehistory_years
    t0 = time.time()
    _make_people(w, start_year)
    _make_founders(w, y0)
    breeding.update_stud_fees(w)
    for y in range(y0, start_year):
        prehistory.run_year(w, y)
        if log:
            log(f'{y}年 {time.time() - t0:5.1f}s  現役{len(w.live("racing"))} 繁殖牝馬{len(w.live("broodmare"))} '
                f'種牡馬{len(w.live("stallion"))} 当歳{sum(1 for h in w.horses.values() if h.birth_year == y)}')
    w.year = start_year
    w.week = 0
    # 現役馬の状態を初期化(前史の馬は年明けから順次出走できる)
    for h in w.live('racing'):
        h.ready_at = start_year * 60 + w.rng.randint(1, 8)
        h.condition = 0.0
        a = start_year - h.birth_year
        h.cur_weight = int(h.pot['body'] - (10 if a == 3 else 0) + w.rng.gauss(0, 6))
        h.dirty = True
    w.flush()
    return w
