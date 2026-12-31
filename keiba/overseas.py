"""海外: 主要レース、外国馬の世界(各地域の上位馬だけ)、外国の人物、日本の人物の海外志向度。

外国馬は地域(欧州・米国・豪州)ごとに架空の祖先から血統がつながる。毎年「重賞級」の馬だけを生産し、
海外の主要レースだけを走らせる(普段のレースは計算しない)。日本の生産・リーディングとは状態で分ける:
  overseas = 外国の現役馬 / f_stallion / f_broodmare = 外国の種牡馬・繁殖牝馬
"""
import math

from . import courses, genetics, names_en, race
from .model import Horse, Person

# 週 曜日 場 競走名 格 芝ダ 距離 年齢 性別 1着賞金(万円) 頭数
_RACES = """
8 土 キングアブドゥルアジーズ サウジカップ G1 ダ 1800 4+ - 150000 14
13 土 メイダン UAEダービー G2 ダ 1900 3 - 8700 14
13 土 メイダン ドバイゴールデンシャヒーン G1 ダ 1200 3+ - 17000 14
13 土 メイダン ドバイターフ G1 芝 1800 3+ - 42000 16
13 土 メイダン ドバイシーマクラシック G1 芝 2400 3+ - 52000 14
13 土 メイダン ドバイワールドカップ G1 ダ 2000 3+ - 104000 14
17 日 シャティン クイーンエリザベス2世カップ G1 芝 2000 3+ - 27000 14
18 土 チャーチルダウンズ ケンタッキーダービー G1 ダ 2000 3 - 46000 20
19 日 シャティン チャンピオンズマイル G1 芝 1600 3+ - 26000 14
23 土 エプソム ダービーステークス G1 芝 2400 3 - 16000 16
25 火 アスコット セントジェームスパレスステークス G1 芝 1600 3 - 8000 12
25 水 アスコット プリンスオブウェールズステークス G1 芝 2000 4+ - 11500 12
30 土 アスコット キングジョージ6世&クイーンエリザベスステークス G1 芝 2400 3+ - 13000 12
31 水 グッドウッド サセックスステークス G1 芝 1600 3+ - 11000 12
33 日 ドーヴィル ジャックルマロワ賞 G1 芝 1600 3+ - 9000 14
34 水 ヨーク インターナショナルステークス G1 芝 2100 3+ - 15000 12
37 土 レパーズタウン アイリッシュチャンピオンステークス G1 芝 2000 3+ - 13000 12
37 日 ロンシャン ニエル賞 G2 芝 2400 3 - 1200 10
37 日 ロンシャン ヴェルメイユ賞 G1 芝 2400 3+ 牝 5500 12
37 日 ロンシャン フォワ賞 G2 芝 2400 4+ - 1200 10
40 日 ロンシャン 凱旋門賞 G1 芝 2400 3+ - 46000 18
42 土 アスコット チャンピオンステークス G1 芝 2000 3+ - 14000 14
42 土 コーフィールド コーフィールドカップ G1 芝 2400 3+ - 30000 18
43 土 ムーニーヴァレー コックスプレート G1 芝 2000 3+ - 30000 14
44 火 フレミントン メルボルンカップ G1 芝 3200 3+ - 44000 24
44 土 サンタアニタ ブリーダーズカップ・フィリー&メアターフ G1 芝 2200 3+ 牝 15600 14
44 土 サンタアニタ ブリーダーズカップ・マイル G1 芝 1600 3+ - 15600 14
44 土 サンタアニタ ブリーダーズカップ・ターフ G1 芝 2400 3+ - 31000 14
44 土 サンタアニタ ブリーダーズカップ・クラシック G1 ダ 2000 3+ - 47000 14
50 日 シャティン 香港ヴァーズ G1 芝 2400 3+ - 26000 14
50 日 シャティン 香港スプリント G1 芝 1200 3+ - 26000 14
50 日 シャティン 香港マイル G1 芝 1600 3+ - 33000 14
50 日 シャティン 香港カップ G1 芝 2000 3+ - 40000 14
"""

SHORT = {'クイーンエリザベス2世カップ': 'QE2世C', 'キングジョージ6世&クイーンエリザベスステークス': 'キングジョージ',
         'セントジェームスパレスステークス': 'セントジェームスパレスS', 'プリンスオブウェールズステークス': 'プリンスオブウェールズS',
         'インターナショナルステークス': '英インターナショナル', 'アイリッシュチャンピオンステークス': '愛チャンピオンS',
         'チャンピオンステークス': '英チャンピオンS', 'ダービーステークス': '英ダービー',
         'ドバイシーマクラシック': 'ドバイシーマC', 'ドバイワールドカップ': 'ドバイWC', 'ドバイゴールデンシャヒーン': 'Dゴールデンシャヒーン',
         'ブリーダーズカップ・クラシック': 'BCクラシック', 'ブリーダーズカップ・ターフ': 'BCターフ', 'ブリーダーズカップ・マイル': 'BCマイル',
         'ブリーダーズカップ・フィリー&メアターフ': 'BCフィリー&メアT', 'ケンタッキーダービー': 'ケンタッキーD',
         'サセックスステークス': 'サセックスS', 'コーフィールドカップ': 'コーフィールドC', 'メルボルンカップ': 'メルボルンC'}

# 開催国 → 出てくる外国馬の地域(主, 従)
_FIELD_REGIONS = {'仏': ('欧', '欧'), '英': ('欧', '欧'), '愛': ('欧', '欧'), 'UAE': ('欧', '米'), 'サウジ': ('米', '欧'),
                  '香港': ('香', '欧'), '米': ('米', '欧'), '豪': ('豪', '欧')}
# 地域: 所属国の候補、生産頭数(年)、祖先の性格(育種価への上乗せ)
REGIONS = {
    '欧': dict(countries=['英', '愛', '仏'], crop=120, bias=dict(turf=9, dirt=-8, heavy=9, stamina=5, sharp=-2, dist=250)),
    '米': dict(countries=['米'], crop=90, bias=dict(dirt=7, turf=-4, speed=2, power=4, start=5, dist=-100)),
    '豪': dict(countries=['豪'], crop=60, bias=dict(speed=5, sharp=2, turf=6, dirt=-6, dist=-250)),
}
HK_PER_YEAR = 25          # 毎年、欧州・豪州から香港へ移籍する馬
JP_PER_RACE = 4           # 1レースに遠征する日本馬の上限
ABROAD_ADJ = -0.3         # 日本馬の遠征の不利(輸送・環境)
EUROPE_EXTRA = -1.5       # 欧州はさらに(深い芝・起伏・少頭数のペース)
FIRST_TRIP = -0.5         # 初めての海外
# 外国馬の上位の水準 = 日本の同世代の上位 + この差(毎年寄せる。外国馬だけが強くなり続けないように)
LEVEL_OFFSET = {'欧': 0.5, '米': 1.0, '豪': -1.0}
TOP_N = 30
AWAY_ADJ = -1.5           # 外国馬が自分の地域の外で走るとき


def races():
    out = []
    for line in _RACES.strip().splitlines():
        wk, wd, venue, name, grade, surf, dist, age, sex, prize, field = line.split()
        out.append(dict(week=int(wk), weekday=wd, venue=venue, name=name, grade=grade, surface=surf,
                        distance=int(dist), age=age, sex='' if sex == '-' else sex, prize=int(prize),
                        field=int(field), country=courses.OVERSEAS_VENUES[venue]))
    return out


def region_of(country):
    for reg, d in REGIONS.items():
        if country in d['countries']:
            return reg
    return '香' if country == '香' else '欧'


# ---- 人物 -----------------------------------------------------------------------

def ensure_people(w):
    """外国の調教師・騎手、日本の馬主・調教師の海外志向度。"""
    rng = w.rng
    have = {}
    for p in w.people.values():
        if p.active and p.kind in ('jockey', 'trainer') and p.region in names_en.COUNTRY_CODE:
            have[(p.kind, p.region)] = have.get((p.kind, p.region), 0) + 1
    for c in ('英', '愛', '仏', '米', '豪', '香'):
        for _ in range(8 - have.get(('jockey', c), 0)):   # 引退で減った分も補う
            kana, en = names_en.make_person_name(rng)
            w.add_person(Person(kind='jockey', name=kana, name_en=en, sex='男',
                                birth_year=w.year - rng.randint(22, 42), region=c,
                                skill=round(rng.gauss(60, 8), 1), from_year=w.year - 10))
        for _ in range(5 - have.get(('trainer', c), 0)):
            kana, en = names_en.make_person_name(rng)
            w.add_person(Person(kind='trainer', name=kana, name_en=en, sex='男',
                                birth_year=w.year - rng.randint(35, 65), region=c,
                                skill=round(rng.gauss(58, 8), 1), scale=30, from_year=w.year - 15))
    for p in w.people.values():
        if p.intl is None and p.kind in ('owner', 'trainer') and p.region in (None, '美浦', '栗東'):
            big = p.kind == 'owner' and p.prefix
            p.intl = round(min(1.0, max(0.0, rng.betavariate(2, 4) + (0.15 if big else 0))), 2)
            p.dirty = True


# ---- 外国馬の世界 ---------------------------------------------------------------

def _make(w, sex, by, country, bv, sire=None, dam=None, status='overseas', line=None):
    rng = w.rng
    pot = genetics.potential(rng, bv, sex)
    if sire:
        gene = genetics.inherit_color_gene(rng, sire.color_gene, dam.color_gene)
    else:
        gene = genetics.random_color_gene(rng)
    kana, en = names_en.make_horse_name(rng, w.used_names, w.used_en)
    h = Horse(name=kana, name_en=en, sex=sex, birth_year=by, country=country,
              color=genetics.color_name(gene, rng), color_gene=gene, sire_id=sire.id if sire else None,
              dam_id=dam.id if dam else None, status=status, bv=bv, pot=pot, cls='open', prehistory=1,
              inbreed_f=0.0, nick=0.0)
    h.hand, h.venue_aff = genetics.birth_extras(rng)
    w.add_horse(h)
    h.line_id = sire.line_id if sire else h.id
    return h


def _biased_bv(rng, bias, quality):
    bv = genetics.founder_bv(rng, quality=quality)
    for k, v in bias.items():
        bv[k] += v
    return bv


def _foreign_rating(h, age=4.5):
    """地域で「重賞級」を選ぶときの総合力(得意な条件での力)。"""
    best = -1e9
    for surf in ('芝', 'ダ'):
        apt = h.pot['turf' if surf == '芝' else 'dirt']
        best = max(best, genetics.rating(h.pot, age, surf, h.pot['dist']) + (apt - 50) * 0.2)
    return best


def _crop(w, reg, year, n, status_for_age):
    """地域 reg の year 年生まれの世代を作る。候補を多めに作り、上位 n 頭だけ残す(重賞級だけを扱うため)。"""
    rng = w.rng
    sts = [h for h in w.horses.values() if h.status == 'f_stallion' and region_of(h.country) == reg]
    mares = [h for h in w.horses.values() if h.status == 'f_broodmare' and region_of(h.country) == reg]
    if not sts or not mares:
        return []
    wts = [max(1.0, h.earnings / 1000 + 5 * h.g1_wins + 1) for h in sts]
    cands = []
    for _ in range(n * 2):
        s = rng.choices(sts, weights=wts)[0]
        m = rng.choice(mares)
        bv = genetics.child_bv(rng, s.bv, m.bv, ([], 0.0))
        sex = '牡' if rng.random() < 0.55 else '牝'
        pot = genetics.potential(rng, bv, sex)
        tmp = Horse(pot=pot, bv=bv, sex=sex)
        cands.append((_foreign_rating(tmp), s, m, bv, sex))
    cands.sort(key=lambda x: -x[0])
    out = []
    for _r, s, m, bv, sex in cands[:n]:
        country = rng.choice(REGIONS[reg]['countries'])
        h = _make(w, sex, year, country, bv, s, m, status=status_for_age)
        out.append(h)
    return out


def ensure_world(w):
    """外国馬の世界がなければ作る(祖先から20年分の生産をすばやく回す)。"""
    if any(h.country for h in w.horses.values()):
        return
    ensure_people(w)
    rng = w.rng
    y0 = w.year - 20
    for reg, d in REGIONS.items():
        for _ in range(12):   # 祖先の種牡馬(各系統の祖)
            bv = _biased_bv(rng, d['bias'], 1.1)
            _make(w, '牡', y0 - rng.randint(6, 12), rng.choice(d['countries']), bv, status='f_stallion')
        for _ in range(120):
            bv = _biased_bv(rng, d['bias'], 0.5)
            _make(w, '牝', y0 - rng.randint(3, 10), rng.choice(d['countries']), bv, status='f_broodmare')
    for y in range(y0, w.year):
        for reg, d in REGIONS.items():
            _crop(w, reg, y, d['crop'], 'foal')
        _cycle(w, y, quiet=True)
    for h in w.horses.values():
        if h.country and h.status == 'foal' and w.year - h.birth_year >= 2:
            h.status = 'overseas'
    for by in range(w.year - 8, w.year):   # 今いる世代の水準も日本に合わせる
        anchor(w, by)
    # 現役世代からも香港へ移籍させておく
    for age in (3, 4, 5, 6):
        cands = [h for h in w.horses.values() if h.status == 'overseas' and h.country in ('英', '愛', '豪')
                 and w.year - h.birth_year == age and h.sex != '牝']
        rng.shuffle(cands)
        for h in cands[:HK_PER_YEAR]:
            h.country = '香'
            w.ped[h.id] = w.ped[h.id][:5] + ('香',)
    _assign_trainers(w)


def _assign_trainers(w):
    rng = w.rng
    by_c = {}
    for p in w.people.values():
        if p.kind == 'trainer' and p.region in ('英', '愛', '仏', '米', '豪', '香'):
            by_c.setdefault(p.region, []).append(p)
    for h in w.horses.values():
        if h.country and h.status == 'overseas' and not h.trainer_id:
            h.trainer_id = rng.choice(by_c.get(h.country) or by_c['英']).id
            h.dirty = True


def _cycle(w, y, quiet=False):
    """外国馬の1年の終わり: 前史中は成績を簡易に付け、引退・種牡馬/繁殖入り・香港移籍。"""
    rng = w.rng
    for h in [h for h in w.horses.values() if h.country and h.status in ('overseas', 'foal')]:
        a = y - h.birth_year
        if quiet and a >= 2:   # 前史: 年齢に応じた簡単な成績
            r = _foreign_rating(h, a + 0.5)
            wins = max(0, int(rng.gauss((r - 60) / 4, 1)))
            h.starts += rng.randint(3, 6)
            h.wins += min(wins, 4)
            h.earnings += wins * rng.randint(800, 3000)
            if r > 68 and rng.random() < 0.4:
                h.grade_wins += 1
                if r > 72 and rng.random() < 0.5:
                    h.g1_wins += 1
            if h.status == 'foal':
                h.status = 'overseas'
        if a >= 2 and h.status == 'foal':
            h.status = 'overseas'
        p = {2: 0.05, 3: 0.25, 4: 0.4, 5: 0.6}.get(a, 0.0 if a < 2 else 0.9)
        if h.sex == '牝' and a >= 4:
            p += 0.2
        if h.status == 'overseas' and rng.random() < p:
            _retire_foreign(w, h, f'{y}-12-28')
    # 毎年、香港へ移籍する馬
    if not quiet:
        cands = [h for h in w.horses.values() if h.status == 'overseas' and h.country in ('英', '愛', '豪')
                 and y - h.birth_year == 3 and h.sex != '牝']
        rng.shuffle(cands)
        for h in cands[:HK_PER_YEAR]:
            h.country = '香'
            w.ped[h.id] = w.ped[h.id][:5] + ('香',)
            h.trainer_id = None
            h.dirty = True
        _assign_trainers(w)
    # 種牡馬・繁殖牝馬の数を保つ
    for reg in REGIONS:
        for status, cap in (('f_stallion', 15), ('f_broodmare', 150)):
            pool = [h for h in w.horses.values() if h.status == status and region_of(h.country) == reg]
            pool.sort(key=lambda h: -(h.earnings + 5000 * h.g1_wins) + (y - h.birth_year) * 300)
            for h in pool[cap:]:
                h.status = 'retired'
                h.dirty = True
            for h in pool:
                if y - h.birth_year > (22 if status == 'f_stallion' else 18):
                    h.status = 'retired'
                    h.dirty = True


def _retire_foreign(w, h, date):
    h.retire_date = date
    h.retire_reason = '引退'
    reg = region_of(h.country)
    if h.sex == '牡' and (h.g1_wins or h.grade_wins >= 2):
        h.status = 'f_stallion'
        h.country = h.country if h.country != '香' else REGIONS['豪']['countries'][0]
    elif h.sex == '牝' and reg in REGIONS:
        h.status = 'f_broodmare'
    else:
        h.status = 'retired'
    h.dirty = True


def year_end(w, y):
    """外国馬の年末処理と、来年の世代の誕生。"""
    _cycle(w, y)
    for reg, d in REGIONS.items():
        _crop(w, reg, y + 1, d['crop'], 'foal')
    anchor(w, y + 1, ref_year=y)


def _top_level(hs):
    v = sorted((race.core_ability(h, 4.5) for h in hs), reverse=True)[:TOP_N]
    return sum(v) / len(v) if v else None


APT_TRAITS = ('turf', 'dirt', 'heavy')


def _jp_level(w, by):
    """日本の by 年生まれの上位の水準と、適性の平均。"""
    hs = [h for h in w.horses.values() if h.birth_year == by and not h.country]
    if len(hs) < TOP_N:
        hs = [Horse.from_row(r) for r in w.con.execute(
            'SELECT * FROM horse WHERE birth_year=? AND country IS NULL', (by,))]
    if not hs:
        return None, {}
    return _top_level(hs), {k: sum(h.pot[k] for h in hs) / len(hs) for k in APT_TRAITS}


def anchor(w, by, ref_year=None):
    """by 年生まれの外国馬の上位の水準を、日本の ref_year 年生まれの上位 + 地域の差 に合わせる。"""
    jp, jp_apt = _jp_level(w, ref_year or by)
    if jp is None:
        return
    groups = {}
    for h in w.horses.values():
        if h.country and h.birth_year == by:
            groups.setdefault(region_of(h.country), []).append(h)
    for reg, crop in groups.items():
        off = LEVEL_OFFSET.get(reg, -0.5)   # 香港は -0.5
        lv = _top_level(crop)
        if lv is None:
            continue
        shift = jp + off - lv
        # 芝・ダート・重馬場の適性も、日本の平均 + 地域の個性 にそろえる(選抜で際限なく上がらないように)
        bias = REGIONS.get(reg, REGIONS['豪'])['bias']
        apt_shift = {k: jp_apt[k] + bias.get(k, 0) - sum(h.pot[k] for h in crop) / len(crop) for k in APT_TRAITS}
        for h in crop:
            for k in genetics.RUNNING:
                h.bv[k] += shift
                h.pot[k] += shift
            for k, d in apt_shift.items():
                h.bv[k] += d
                h.pot[k] += d
            h.dirty = True


# ---- 出走 ---------------------------------------------------------------------

def foreign_entries(w, r, n, now):
    """海外レースに出る外国馬を n 頭選ぶ(開催地の地域の馬が中心)。"""
    rng = w.rng
    main, sub = _FIELD_REGIONS.get(r['country'], ('欧', '欧'))
    c = courses.course(r['venue'], r['surface'], r['distance'])
    cands = []
    for h in w.horses.values():
        if h.status != 'overseas' or (h.ready_at or 0) > now:
            continue
        a = w.year - h.birth_year
        if r['age'] == '3' and a != 3 or r['age'] == '3+' and a < 3 or r['age'] == '4+' and a < 4 or a < 3:
            continue
        if r['sex'] == '牝' and h.sex != '牝':
            continue
        reg = region_of(h.country)
        if reg not in (main, sub):
            continue
        age = a + (w.week - 0.5) / 52
        est = race.core_ability(h, age) + race.aptitude(h, c, '良', age)
        if reg != main:
            est -= 3   # 遠征してくる馬は少ない
        cands.append((est + rng.gauss(0, 2.5), h))
    cands.sort(key=lambda x: -x[0])
    out = []
    for est, h in cands[:n]:
        h.tmp['est'] = est
        out.append(h)
    return out


# 来日する外国馬: レース名 → (最大頭数, 来る地域)
INVITE = {'ジャパンC': (3, ('欧', '米', '豪', '香')), '有馬記念': (1, ('欧',)),
          'スプリンターズS': (1, ('香', '豪')), '高松宮記念': (1, ('香', '豪')),
          '安田記念': (1, ('香', '欧')), 'マイルチャンピオンシップ': (1, ('欧', '香')),
          'チャンピオンズC': (1, ('米',)), 'フェブラリーS': (1, ('米',))}


def visitors(w, r, now):
    """日本のレースに来日する外国馬。"""
    if r['name'] not in INVITE:
        return []
    rng = w.rng
    n_max, regs = INVITE[r['name']]
    n = sum(1 for _ in range(n_max) if rng.random() < 0.6)
    if not n:
        return []
    c = courses.course(r['venue'], r['surface'], r['distance'])
    cands = []
    for h in w.horses.values():
        if h.status != 'overseas' or (h.ready_at or 0) > now or region_of(h.country) not in regs:
            continue
        a = w.year - h.birth_year
        if a < 3 or (r['sex'] == '牝' and h.sex != '牝') or not (h.grade_wins or h.g1_wins):
            continue
        age = a + (w.week - 0.5) / 52
        cands.append((race.core_ability(h, age) + race.aptitude(h, c, '良', age) + rng.gauss(0, 3), h))
    cands.sort(key=lambda x: -x[0])
    out = []
    for est, h in cands[:n]:
        h.tmp['est'] = est
        out.append(h)
    return out


def adjustment(w, h, r):
    """遠征・地元による実力の補正。"""
    if h.status == 'overseas':
        if r['venue'] in courses.VENUES:   # 日本への遠征(来日)
            return AWAY_ADJ - 0.5
        reg = region_of(h.country)
        c = r.get('country')
        home = reg == '欧' and c in ('英', '愛', '仏') or reg == '米' and c == '米' \
            or reg == '豪' and c == '豪' or reg == '香' and c == '香港'
        return 0.0 if home else AWAY_ADJ
    if r.get('overseas'):
        adj = ABROAD_ADJ + (EUROPE_EXTRA if r['venue'] in courses.EUROPE else 0.0)
        if not h.tmp.get('abroad_before'):
            adj += FIRST_TRIP
        return adj
    return 0.0


def wants_abroad(w, h):
    """馬主・調教師の海外志向度から、遠征を考える度合い(0〜1)。"""
    o = w.people.get(h.owner_id)
    t = w.people.get(h.trainer_id)
    oi = (o.intl if o and o.intl is not None else 0.2)
    ti = (t.intl if t and t.intl is not None else 0.2)
    return math.sqrt(oi * ti)
