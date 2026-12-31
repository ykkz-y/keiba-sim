"""馬・世界のデータ構造と、DBとの読み書き。

現役・繁殖中など「動いている」馬だけをメモリに持ち、引退した馬は DB に書き出して
メモリからは外す(血統表用に 父・母・名前 だけは軽い辞書で持ち続ける)。
"""
import json
import operator
import random
import struct

from . import db, names_en, program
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
COLUMNS = (_SCALAR + ['venue_aff'] + [f'bv_{k}' for k in TRAITS] + [f'pot_{k}' for k in TRAITS]
           + ['seq', 'memo'])
_state = operator.attrgetter(*STATE, 'seq')
# Horse.tmp のうち、週をまたいで結果に効くもの。セーブに入れ、開き直したときに戻す
MEMO = ('excluded', 'dwait', 'abroad_before', 'lv')
_EXACT = struct.Struct(f'<{len(TRAITS) * 2}d')


class Horse:
    __slots__ = _SCALAR + ['venue_aff', 'bv', 'pot', 'dirty', 'tmp', 'seq', 'written']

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
        self.seq = kw.get('seq')
        self.written = None   # セーブに書いてある状態(state)。同じなら書き直さない

    def age(self, year):
        return year - self.birth_year

    def state(self):
        """生まれた後に変わりうる列の値(STATE、seq、memo の順)。"""
        return _state(self) + (self.memo(),)

    def memo(self):
        m = {k: self.tmp[k] for k in MEMO if self.tmp.get(k)}
        return json.dumps(m) if m else None

    def to_row(self):
        row = [getattr(self, k) for k in _SCALAR]
        row.append(json.dumps(self.venue_aff, ensure_ascii=False) if self.venue_aff else None)
        row += [round(self.bv[k], 3) for k in TRAITS]
        row += [round(self.pot[k], 3) for k in TRAITS]
        row += [self.seq, self.memo()]
        return row

    def exact_row(self):
        return (self.id, _EXACT.pack(*[self.bv[k] for k in TRAITS], *[self.pot[k] for k in TRAITS]))

    @classmethod
    def from_row(cls, r):
        keys = set(r.keys())
        kw = {k: (r[k] if k in keys else None) for k in _SCALAR}
        kw['venue_aff'] = json.loads(r['venue_aff']) if r['venue_aff'] else {}
        kw['bv'] = {k: r[f'bv_{k}'] for k in TRAITS}
        kw['pot'] = {k: r[f'pot_{k}'] for k in TRAITS}
        kw['seq'] = r['seq']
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
        self.next_seq = 1        # World.horses に入れた順の番号
        self._saved_names = (set(), set())   # セーブにある使用中の馬名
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
        self.adopt(h)
        self.ped[h.id] = (h.sire_id, h.dam_id, h.name, h.sex, h.birth_year, h.country)
        if h.name_en:
            self.name_en[h.id] = h.name_en
        return h

    def adopt(self, h):
        """馬をメモリーに入れる。並び順は抽選の結果に効くので、番号を付けてセーブに残す。"""
        old = self.horses.get(h.id)
        h.seq = old.seq if old else self.next_seq
        if not old:
            self.next_seq += 1
        if h.tmp.get('in_db'):   # DB から呼び戻した馬は、DB の(丸めた)値をそのまま使う
            self.con.execute('DELETE FROM horse_exact WHERE id=?', (h.id,))
        self.horses[h.id] = h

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
    def flush(self, full=True):
        """変更のあった馬・人物を DB に書き、動いていない馬をメモリから外す。確定(commit)はしない。

        full=True のときは動いている馬すべて(調子などの細かい変化を含む)を書く。セーブの区切りで使う。
        """
        ph = ','.join('?' * len(COLUMNS))
        new, exact, upd = [], [], []
        for h in self.horses.values():
            if not (h.dirty or full):
                continue
            state = h.state()
            if not h.tmp.get('in_db'):
                new.append(h.to_row())
                exact.append(h.exact_row())
                h.tmp['in_db'] = True
            elif state != h.written:
                upd.append(state + (h.id,))
            h.written = state
            h.dirty = False
        self.con.executemany(f'INSERT OR REPLACE INTO horse({",".join(COLUMNS)}) VALUES ({ph})', new)
        self.con.executemany('INSERT OR REPLACE INTO horse_exact VALUES (?,?)', exact)
        sets = ','.join(f'{k}=?' for k in STATE + ['seq', 'memo'])
        self.con.executemany(f'UPDATE horse SET {sets} WHERE id=?', upd)
        gone = [h.id for h in self.horses.values() if h.status not in LIVE]
        self.con.executemany('DELETE FROM horse_exact WHERE id=?', [(i,) for i in gone])
        for hid in gone:
            del self.horses[hid]
        prow = [[getattr(p, k) for k in Person.FIELDS] for p in self.people.values() if p.dirty]
        ph = ','.join('?' * len(Person.FIELDS))
        self.con.executemany(f'INSERT OR REPLACE INTO person({",".join(Person.FIELDS)}) VALUES ({ph})', prow)
        for p in self.people.values():
            p.dirty = False
        self._flush_names()
        db.set_meta(self.con, seed=self.seed, year=self.year, week=self.week, par=self.par,
                    mare_target=self.mare_target, drift=self.drift, next_seq=self.next_seq,
                    show_all=self.show_all, alpha_names=self.alpha_names)
        db.save_rng(self.con, self.rng)

    def _flush_names(self):
        for en, (names, saved) in enumerate(zip((self.used_names, self.used_en), self._saved_names)):
            self.con.executemany('INSERT INTO used_name VALUES (?,?)', [(en, n) for n in names - saved])
            self.con.executemany('DELETE FROM used_name WHERE en=? AND name=?', [(en, n) for n in saved - names])
        self._saved_names = (set(self.used_names), set(self.used_en))

    @classmethod
    def load(cls, path):
        con = db.connect(path)
        w = cls(path)
        w.con = con
        meta = db.get_meta(con)
        w.seed, w.year, w.week = meta['seed'], meta['year'], meta['week']
        w.par, w.drift, w.mare_target = meta['par'], meta['drift'], meta['mare_target']
        w.show_all, w.alpha_names, w.next_seq = meta['show_all'], meta['alpha_names'], meta['next_seq']
        w.rng = db.load_rng(con)
        for r in con.execute('SELECT id, sire_id, dam_id, name, sex, birth_year, country, name_en FROM horse'):
            w.ped[r[0]] = (r[1], r[2], r[3], r[4], r[5], r[6])
            if r[7]:
                w.name_en[r[0]] = r[7]
        ph = ','.join('?' * len(LIVE))
        rows = con.execute(f'SELECT h.*, e.v AS exact FROM horse h LEFT JOIN horse_exact e ON e.id=h.id '
                           f'WHERE h.status IN ({ph})', LIVE).fetchall()
        for r in sorted(rows, key=lambda r: r['seq']):
            h = Horse.from_row(r)
            if r['memo']:
                h.tmp.update(json.loads(r['memo']))
            if r['exact']:
                v = _EXACT.unpack(r['exact'])
                h.bv = dict(zip(TRAITS, v[:len(TRAITS)]))
                h.pot = dict(zip(TRAITS, v[len(TRAITS):]))
            h.written = h.state()
            w.horses[h.id] = h
        for r in con.execute('SELECT * FROM person ORDER BY id'):
            p = Person(**{k: r[k] for k in Person.FIELDS})
            p.dirty = False
            w.people[p.id] = p
        for r in con.execute('SELECT line_a, line_b, value FROM nick'):
            w.nicks[(r[0], r[1])] = r[2]
        names = (set(), set())
        for en, n in con.execute('SELECT en, name FROM used_name'):
            names[en].add(n)
        w.used_names, w.used_en = names
        w._saved_names = (set(names[0]), set(names[1]))
        if w.week > 0:   # 年の途中ならその年の番組を作り直す(シードから決まる)
            w.program = program.build_year(w.year, random.Random(w.seed * 1000 + w.year))
        w.next_horse_id = (max(w.ped) if w.ped else 0) + 1
        w.next_person_id = (max(w.people) if w.people else 0) + 1
        return w
