"""馬・世界のデータ構造と、DBとの読み書き。

現役・繁殖中など「動いている」馬だけをメモリに持ち、引退した馬は DB に書き出して
メモリからは外す(血統表用に 父・母・名前 だけは軽い辞書で持ち続ける)。
"""
import json
import random

from . import db, names_en
from .genetics import TRAITS

# local = 地方所属(交流重賞にだけ出る)。overseas / f_stallion / f_broodmare = 海外の現役馬・種牡馬・繁殖牝馬
LIVE = ('foal', 'racing', 'stallion', 'broodmare', 'local', 'overseas', 'f_stallion', 'f_broodmare')

_SCALAR = ['id', 'name', 'sex', 'birth_year', 'color', 'color_gene', 'sire_id', 'dam_id', 'family_id', 'line_id',
           'breeder_id', 'owner_id', 'trainer_id', 'status', 'debut_date', 'retire_date', 'retire_reason',
           'death_year', 'inbreed_f', 'nick', 'hand', 'style', 'cls', 'starts', 'wins', 'seconds', 'thirds',
           'earnings', 'grade_wins', 'g1_wins', 'prehistory', 'stud_fee', 'value',
           'ready_at', 'condition', 'cur_weight', 'last_race', 'last_jockey', 'injury',
           'rating_turf', 'rating_dirt', 'runs_turf', 'runs_dirt', 'form', 'target_dist', 'target', 'country',
           'name_en', 'origin', 'late']
# 生まれた後に変わりうる列(既に DB にある馬はこれだけ UPDATE する)
STATE = [k for k in _SCALAR if k not in ('id', 'birth_year', 'color', 'color_gene', 'sire_id', 'dam_id',
                                         'line_id', 'inbreed_f', 'nick', 'hand')]
COLUMNS = _SCALAR + ['venue_aff'] + [f'bv_{k}' for k in TRAITS] + [f'pot_{k}' for k in TRAITS]


class Horse:
    __slots__ = _SCALAR + ['venue_aff', 'bv', 'pot', 'dirty', 'tmp']

    def __init__(self, **kw):
        for k in _SCALAR:
            setattr(self, k, kw.get(k))
        for k in ('starts', 'wins', 'seconds', 'thirds', 'earnings', 'grade_wins', 'g1_wins', 'prehistory',
                  'runs_turf', 'runs_dirt'):
            if getattr(self, k) is None:
                setattr(self, k, 0)
        self.venue_aff = kw.get('venue_aff') or {}
        self.bv = kw.get('bv') or {}
        self.pot = kw.get('pot') or {}
        self.dirty = True
        self.tmp = {}

    def age(self, year):
        return year - self.birth_year

    def state_row(self):
        return [getattr(self, k) for k in STATE] + [self.id]

    def to_row(self):
        row = [getattr(self, k) for k in _SCALAR]
        row.append(json.dumps(self.venue_aff, ensure_ascii=False) if self.venue_aff else None)
        row += [round(self.bv[k], 3) for k in TRAITS]
        row += [round(self.pot[k], 3) for k in TRAITS]
        return row

    @classmethod
    def from_row(cls, r):
        keys = set(r.keys())
        kw = {k: (r[k] if k in keys else None) for k in _SCALAR}
        kw['venue_aff'] = json.loads(r['venue_aff']) if r['venue_aff'] else {}
        kw['bv'] = {k: r[f'bv_{k}'] for k in TRAITS}
        kw['pot'] = {k: r[f'pot_{k}'] for k in TRAITS}
        h = cls(**kw)
        h.dirty = False
        h.tmp['in_db'] = True
        return h


class Person:
    __slots__ = ['id', 'kind', 'name', 'sex', 'birth_year', 'region', 'prefix', 'skill', 'scale', 'money',
                 'active', 'from_year', 'to_year', 'intl', 'name_en', 'dirty']
    FIELDS = __slots__[:-1]

    def __init__(self, **kw):
        for k in self.FIELDS:
            setattr(self, k, kw.get(k))
        if self.active is None:
            self.active = 1
        self.dirty = True


class World:
    def __init__(self, path, seed=None):
        self.path = path
        self.seed = seed
        self.program = []        # 今年の番組(season.new_year で作る)
        self.par = 55.0          # 標準タイムに対応する実力
        self.show_all = False    # すべての馬の能力を表示する(デバッグ用設定)
        self.alpha_names = False  # 外国馬・外国人の名前をアルファベットで表示する
        self.name_en = {}         # 外国馬の英字名 id -> name
        self.used_en = set()
        self.con = None
        self.rng = random.Random(seed)
        self.year = 0
        self.week = 0
        self.horses = {}        # id -> Horse(動いている馬)
        self.ped = {}           # id -> (sire_id, dam_id, name, sex, birth_year) 全馬
        self.people = {}        # id -> Person
        self.used_names = set()
        self.nicks = {}         # (line_a, line_b) -> value
        self.next_horse_id = 1
        self.next_person_id = 1
        self.drift = {}           # 世代平均の育種価のずれ(genetics.child_bv)
        self.mare_target = 9500   # 繁殖牝馬の目標頭数(前史では段階的に増やす)

    # ---- 参照 ----
    def parents(self, hid):
        p = self.ped.get(hid)
        return (p[0], p[1]) if p else (None, None)

    def name_of(self, hid):
        p = self.ped.get(hid)
        if not p:
            return '?'
        if p[2]:
            if not p[5]:
                return p[2]
            if self.alpha_names and hid in self.name_en:
                return f'{self.name_en[hid]} ({names_en.COUNTRY_CODE.get(p[5], p[5])})'
            return f'{p[2]}({p[5]})'
        dam = self.ped.get(p[1])
        return f'{dam[2] if dam else "?"}の{p[4]}'

    def person_name(self, pid):
        p = self.people.get(pid)
        if p is None:
            return ''
        return p.name_en if self.alpha_names and p.name_en else p.name

    def live(self, status):
        return [h for h in self.horses.values() if h.status == status]

    def people_of(self, kind, active=True):
        return [p for p in self.people.values() if p.kind == kind and (p.active or not active)]

    def jra_people(self, kind):
        """JRA(美浦・栗東)所属の現役の騎手・調教師。"""
        return [p for p in self.people.values() if p.kind == kind and p.active and p.region in ('美浦', '栗東')]

    def pick_breeder(self):
        bs = self.people_of('breeder')
        return self.rng.choices(bs, weights=[b.scale for b in bs])[0].id

    def prune_names(self):
        """使用中の馬名を「直近20年生まれ・未登録でない・重賞勝ち/繁殖入りした馬」に絞る(名前の再利用)。"""
        keep = {p[2] for p in self.ped.values() if p[2] and p[4] >= self.year - 20}
        keep |= {h.name for h in self.horses.values() if h.name}
        for (n,) in self.con.execute("SELECT name FROM horse WHERE name IS NOT NULL AND (grade_wins>0 "
                                     "OR status IN ('stallion','broodmare') OR retire_reason IN ('種牡馬引退','繁殖引退'))"):
            keep.add(n)
        self.used_names = keep
        self.used_en = set(self.name_en.values())

    # ---- 追加 ----
    def add_horse(self, h):
        h.id = self.next_horse_id
        self.next_horse_id += 1
        self.horses[h.id] = h
        self.ped[h.id] = (h.sire_id, h.dam_id, h.name, h.sex, h.birth_year, h.country)
        if h.name_en:
            self.name_en[h.id] = h.name_en
        return h

    def set_name(self, h, name):
        h.name = name
        h.dirty = True
        p = self.ped[h.id]
        self.ped[h.id] = (p[0], p[1], name, p[3], p[4], h.country)

    def add_person(self, p):
        p.id = self.next_person_id
        self.next_person_id += 1
        self.people[p.id] = p
        return p

    def event(self, date, kind, text, horse_id=None, person_id=None):
        self.con.execute('INSERT INTO event(date, kind, text, horse_id, person_id) VALUES (?,?,?,?,?)',
                         (date, kind, text, horse_id, person_id))

    # ---- 保存 ----
    def flush(self, full=False):
        """変更のあった馬・人物を DB に書き、動いていない馬をメモリから外す。

        full=True のときは動いている馬すべて(調子などの細かい変化を含む)を書く。セーブ時・年末に使う。
        """
        ph = ','.join('?' * len(COLUMNS))
        new, upd = [], []
        for h in self.horses.values():
            if not (h.dirty or full):
                continue
            if h.tmp.get('in_db'):
                upd.append(h.state_row())
            else:
                new.append(h.to_row())
                h.tmp['in_db'] = True
            h.dirty = False
        self.con.executemany(f'INSERT OR REPLACE INTO horse({",".join(COLUMNS)}) VALUES ({ph})', new)
        sets = ','.join(f'{k}=?' for k in STATE)
        self.con.executemany(f'UPDATE horse SET {sets} WHERE id=?', upd)
        for hid in [h.id for h in self.horses.values() if h.status not in LIVE]:
            del self.horses[hid]
        prow = [[getattr(p, k) for k in Person.FIELDS] for p in self.people.values() if p.dirty]
        ph = ','.join('?' * len(Person.FIELDS))
        self.con.executemany(f'INSERT OR REPLACE INTO person({",".join(Person.FIELDS)}) VALUES ({ph})', prow)
        for p in self.people.values():
            p.dirty = False
        db.set_meta(self.con, 'year', self.year)
        db.set_meta(self.con, 'week', self.week)
        db.set_meta(self.con, 'par', self.par)
        db.set_meta(self.con, 'mare_target', self.mare_target)
        db.set_meta(self.con, 'drift', json.dumps(self.drift))
        db.set_meta(self.con, 'rng', json.dumps(self.rng.getstate()))
        self.con.commit()

    def rename_foreign(self):
        """外国馬・外国人の名前を英語名(とその読み)に付け直す。古いセーブを開いたとき1回だけ。"""
        import re
        con = self.con
        used = {p[2] for p in self.ped.values() if p[2] and not p[5]}
        used_en = set()
        old_new = {}
        rows = []
        for hid, p in self.ped.items():
            if not p[5] or not p[2]:
                continue
            kana, en = names_en.make_horse_name(self.rng, used, used_en)
            old_new[p[2]] = kana
            self.ped[hid] = (p[0], p[1], kana, p[3], p[4], p[5])
            self.name_en[hid] = en
            h = self.horses.get(hid)
            if h is not None:
                h.name, h.name_en = kana, en
            rows.append((kana, en, hid))
        con.executemany('UPDATE horse SET name=?, name_en=? WHERE id=?', rows)
        for p in self.people.values():
            if p.region in names_en.COUNTRY_CODE:
                p.name, p.name_en = names_en.make_person_name(self.rng)
                p.dirty = True
        # ニュースの文中の古い名前も直す
        pat = re.compile(r'([ァ-ヴー・]+)\((英|愛|仏|米|豪|香)\)')
        upd = []
        for eid, text in con.execute("SELECT id, text FROM event WHERE text LIKE '%(%)%'").fetchall():
            new = pat.sub(lambda m: f'{old_new.get(m.group(1), m.group(1))}({m.group(2)})', text)
            if new != text:
                upd.append((new, eid))
        con.executemany('UPDATE event SET text=? WHERE id=?', upd)
        db.set_meta(con, 'foreign_names', 1)
        con.commit()

    @classmethod
    def load(cls, path):
        w = cls(path)
        w.con = db.connect(path)
        w.year = int(db.get_meta(w.con, 'year'))
        w.week = int(db.get_meta(w.con, 'week'))
        st = json.loads(db.get_meta(w.con, 'rng'))
        w.rng.setstate((st[0], tuple(st[1]), st[2]))
        for r in w.con.execute('SELECT id, sire_id, dam_id, name, sex, birth_year, country, name_en FROM horse'):
            w.ped[r[0]] = (r[1], r[2], r[3], r[4], r[5], r[6])
            if r[7]:
                w.name_en[r[0]] = r[7]
        ph = ','.join('?' * len(LIVE))
        for r in w.con.execute(f'SELECT * FROM horse WHERE status IN ({ph})', LIVE):
            w.horses[r['id']] = Horse.from_row(r)
        for r in w.con.execute('SELECT * FROM person'):
            keys = set(r.keys())
            p = Person(**{k: r[k] for k in Person.FIELDS if k in keys})
            p.dirty = False
            w.people[p.id] = p
        for r in w.con.execute('SELECT line_a, line_b, value FROM nick'):
            w.nicks[(r[0], r[1])] = r[2]
        w.seed = int(db.get_meta(w.con, 'seed') or 0)
        w.par = float(db.get_meta(w.con, 'par', 55.0))
        w.show_all = db.get_meta(w.con, 'show_all', '0') == '1'
        w.alpha_names = db.get_meta(w.con, 'alpha_names', '0') == '1'
        if w.week > 0:   # 年の途中ならその年の番組を作り直す(シードから決まる)
            from . import program
            w.program = program.build_year(w.year, random.Random(w.seed * 1000 + w.year))
        if db.get_meta(w.con, 'rating_version') != '2':
            # 評価値の作り方を変えたので、現役馬の評価値は過去の結果から作り直す(season.public_rating)
            for h in w.horses.values():
                h.rating_turf = h.rating_dirt = None
                h.runs_turf = h.runs_dirt = 0
                h.form = None
                h.dirty = True
            db.set_meta(w.con, 'rating_version', 2)
        if db.get_meta(w.con, 'foreign_names') != '1':
            w.rename_foreign()
        w.prune_names()
        w.drift = json.loads(db.get_meta(w.con, 'drift', '{}'))
        w.mare_target = int(db.get_meta(w.con, 'mare_target', 9500))
        w.next_horse_id = (max(w.ped) if w.ped else 0) + 1
        w.next_person_id = (max(w.people) if w.people else 0) + 1
        return w
