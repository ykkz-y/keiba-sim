"""1年分の番組(全レースの条件)を組み立てる。

名前のある競走は racedata の一覧どおりに置き、残りの枠は時期と競馬場に応じて
新馬・未勝利・1勝〜3勝クラス・オープンの条件戦を自動で組む(1開催日12レース)。
"""
import datetime

from . import courses, racedata

RACES_PER_DAY = 12
DAYS = ('土', '日')

# クラス: 内部キー → (表示名, 1着賞金 万円)
CLASSES = {
    'newcomer': ('新馬', 720),
    'maiden': ('未勝利', 560),
    '1win': ('1勝クラス', 800),
    '2win': ('2勝クラス', 1130),
    '3win': ('3勝クラス', 1550),
    'open': ('オープン', 2400),
}
GRADE_CLASS = {'G1': 'open', 'G2': 'open', 'G3': 'open', 'L': 'open', 'OP': 'open'}

# 時期ごとの1R〜12Rの並び。(年齢, クラス)。'MAIN' はメインレース枠(11R)。
# 年齢 'old' は 1〜22週は4歳以上、23週以降は3歳以上を表す。
_A = [('3', 'maiden'), ('3', 'maiden'), ('3', 'maiden'), ('3', 'newcomer'), ('3', 'maiden'),
      ('3', '1win'), ('old', '1win'), ('old', '1win'), ('old', '1win'), ('old', '2win'), 'MAIN', ('old', '2win')]
_B = [('3', 'maiden'), ('3', 'maiden'), ('3', 'maiden'), ('3', 'maiden'), ('3', '1win'),
      ('old', '1win'), ('old', '1win'), ('old', '1win'), ('old', '2win'), ('old', '2win'), 'MAIN', ('old', '1win')]
_C1 = [('3', 'maiden'), ('3', 'maiden'), ('3', 'maiden'), ('3', 'maiden'), ('2', 'newcomer'),
       ('old', '1win'), ('old', '1win'), ('old', '1win'), ('old', '2win'), ('old', '2win'), 'MAIN', ('old', '1win')]
_C2 = [('3', 'maiden'), ('2', 'maiden'), ('3', 'maiden'), ('3', 'maiden'), ('2', 'newcomer'),
       ('old', '1win'), ('old', '1win'), ('old', '1win'), ('old', '2win'), ('old', '2win'), 'MAIN', ('old', '1win')]
_D = [('2', 'maiden'), ('2', 'maiden'), ('2', 'maiden'), ('2', 'newcomer'), ('2', 'newcomer'),
      ('old', '1win'), ('old', '1win'), ('2', '1win'), ('old', '2win'), ('old', '2win'), 'MAIN', ('old', '1win')]


def _adjust_slot(slot, week, day):
    """出走できる馬が少ない時期の枠を、ほかのクラスに回す(不成立を減らす)。"""
    if slot == ('3', 'newcomer') and (week > 5 or day == '日'):   # 3歳新馬は1月の土曜日だけ
        return ('3', 'maiden')
    if slot == ('2', 'newcomer') and week >= 45 and day == '日':   # 年末の2歳新馬は1日1レース
        return ('2', 'maiden')
    if slot == ('2', '1win') and day == '日':      # 2歳1勝クラスは1日おき
        return ('old', '1win')
    return slot


def _template(week):
    if week <= 12:
        return _A
    if week <= 22:
        return _B
    if week <= 26:
        return _C1
    if week <= 35:
        return _C2
    t = list(_D)
    if week == 36:  # 3歳未勝利の最終週
        t[0] = ('3', 'maiden')
    return t


_OFFSET = {'土': 0, '日': 1, '月': 2, '火': 3, '水': 4, '木': 5, '金': 6}
_BASE = datetime.date(2026, 1, 3)   # 2026年の1週目の土曜日


def week_saturday(year, week):
    """その年の week 週目の土曜日。

    2026年の暦で同じ週番号にあたる日付に、いちばん近い土曜日とする(ダービーは毎年5月末前後、
    有馬記念は12月下旬になる)。1週目が1月3日より前になる年は、1週目だけ年明けの最初の土曜日にずらす。
    """
    target = datetime.date(year, _BASE.month, _BASE.day) + datetime.timedelta(weeks=week - 1)
    shift = (5 - target.weekday()) % 7
    if shift > 2:   # 前寄り(-4〜+2日)に合わせる
        shift -= 7
    d = target + datetime.timedelta(days=shift)
    if week == 1 and d < datetime.date(year, 1, 3):
        d += datetime.timedelta(days=7)
        if d >= week_saturday(year, 2):
            d = datetime.date(year, 1, 3)   # 2週目と重なる場合は1月3・4日に開催
    return d


def weeks_in_year(year):
    return 52


# フルゲートが場の標準と異なるコース
_FULL_GATE = {('中山', '芝', 1200): 16, ('中山', '芝', 1600): 16, ('中山', '芝', 1800): 16, ('中山', '芝', 2500): 16,
              ('中山', '芝', 3600): 16, ('中山', 'ダ', 1200): 16, ('中山', 'ダ', 1800): 16, ('中山', 'ダ', 2400): 16,
              ('阪神', '芝', 1200): 16, ('阪神', 'ダ', 1200): 16, ('中京', '芝', 1200): 18,
              ('東京', 'ダ', 1300): 16, ('京都', 'ダ', 1900): 16, ('中京', 'ダ', 1900): 16}


def max_runners(venue, surface, distance=0):
    if (venue, surface, distance) in _FULL_GATE:
        return _FULL_GATE[(venue, surface, distance)]
    if venue in ('札幌', '函館') and surface == '芝':
        return 14
    if venue in ('札幌', '函館', '福島', '小倉'):
        return 16
    return 18 if surface == '芝' or venue in ('東京', '中山', '京都', '阪神') else 16


def _age_label(age, sex):
    s = {'2': '2歳', '3': '3歳', '3+': '3歳以上', '4+': '4歳以上'}[age]
    return s + ('牝馬' if sex else '')


def _pick_distance(rng, venue, age, cls):
    cands = []
    for surf, dist, w in courses.distances(venue):
        if w == 0:
            continue
        if age == '2' and dist > 2000:
            continue
        if age == '2' and cls == 'newcomer' and dist > 1800:
            continue
        if surf == 'ダ' and cls in ('newcomer', 'maiden'):
            w *= 1.2
        cands.append((surf, dist, w))
    total = sum(w for *_x, w in cands)
    r = rng.random() * total
    for surf, dist, w in cands:
        r -= w
        if r <= 0:
            return surf, dist
    return cands[-1][:2]


UPGRADE_2TO3 = 0.4      # 10Rの2勝クラスを3勝クラスにする割合(3勝クラスの頭数を13頭前後に)
SAT_MAIN_OPEN = 0.3     # 土曜メインをオープンにする割合(残りは3勝クラス)
UPGRADE_1TO2 = 0.25     # 12Rの1勝クラスを2勝クラスにする割合


def _conditional(rng, week, venue, day, slot, main):
    if main:
        age, cls = 'old', ('open' if day == '日' or rng.random() < SAT_MAIN_OPEN else '3win')
    else:
        age, cls = slot
        # 10Rの2勝クラスは一部を3勝クラスに、12Rの1勝クラスは一部を2勝クラスにする
        if slot == ('old', '2win') and rng.random() < UPGRADE_2TO3:
            cls = '3win'
        elif slot == ('old', '1win') and rng.random() < UPGRADE_1TO2:
            cls = '2win'
    if age == 'old':
        age = '4+' if week <= 22 else '3+'
    surf, dist = _pick_distance(rng, venue, age, cls)
    sex = '牝' if rng.random() < (0.2 if cls in ('newcomer', 'maiden', '1win') else 0.15) else ''
    if age in ('2', '3'):
        weight = '馬齢'
    elif cls == 'open':
        weight = 'ハンデ' if rng.random() < 0.3 else '別定'
    elif cls == '3win':
        weight = 'ハンデ' if rng.random() < 0.3 else '定量'
    else:
        weight = '定量'
    cname, prize = CLASSES[cls]
    if cls in ('newcomer', 'maiden', '1win') and age in ('2', '3'):
        prize = {'newcomer': 720, 'maiden': 560, '1win': 800}[cls]
    elif cls == '1win':
        prize = 780
    return dict(name=_age_label(age, sex) + cname, grade='', cls=cls, surface=surf, distance=dist,
                age=age, sex=sex, weight=weight, prize=prize)


def build_year(year, rng):
    """year 年の全レースを、日付・場・R順に並べた dict のリストで返す。"""
    named = {}
    for r in racedata.named_races():
        named.setdefault((r['week'], r['venue'], r['day']), []).append(r)
    races = []
    for week in range(1, 53):
        sat = week_saturday(year, week)
        for venue in racedata.venues_of_week(week):
            for di, day in enumerate(DAYS):
                date = sat + datetime.timedelta(days=di)
                tmpl = _template(week)
                nm = sorted(named.get((week, venue, day), []), key=lambda r: ('G1', 'G2', 'G3', 'L', 'OP').index(r['grade']))
                # 名前付き競走は 11R, 10R, 9R … の順に入れる
                fixed = {11 - i: r for i, r in enumerate(nm)}
                for i in range(RACES_PER_DAY):
                    no = i + 1
                    if no in fixed:
                        src = fixed[no]
                        r = dict(name=src['name'], grade=src['grade'], cls=GRADE_CLASS[src['grade']],
                                 surface=src['surface'], distance=src['distance'], age=src['age'],
                                 sex=src['sex'], weight=src['weight'], prize=src['prize'])
                    else:
                        slot = _adjust_slot(tmpl[i], week, day)
                        r = _conditional(rng, week, venue, day, slot, slot == 'MAIN')
                    c = courses.course(venue, r['surface'], r['distance'])
                    r.update(year=year, week=week, date=date.isoformat(), day='土日月火水木金'[(date.weekday() + 2) % 7], venue=venue, race_no=no,
                             course=c.track, max_runners=max_runners(venue, r['surface'], r['distance']))
                    races.append(r)
    for k in racedata.koryu_races():   # 交流重賞(平日開催)
        date = week_saturday(year, k['week']) + datetime.timedelta(days=racedata.WEEKDAY_OFFSET[k['weekday']])
        races.append(dict(name=k['name'], grade=k['grade'], cls='open', surface='ダ', distance=k['distance'],
                          age=k['age'], sex=k['sex'], weight=k['weight'], prize=k['prize'], year=year,
                          week=k['week'], date=date.isoformat(), day=k['weekday'], venue=k['venue'], race_no=11,
                          course='ダ', max_runners=k['field'], koryu=True, jra_slots=k['jra_slots']))
    from . import overseas
    for o in overseas.races():   # 海外主要レース
        date = week_saturday(year, o['week']) + datetime.timedelta(days=_OFFSET[o['weekday']])
        races.append(dict(name=o['name'], grade=o['grade'], cls='open', surface=o['surface'], distance=o['distance'],
                          age=o['age'], sex=o['sex'], weight='定量', prize=o['prize'], year=year, week=o['week'],
                          date=date.isoformat(), day=o['weekday'], venue=o['venue'], race_no=11,
                          course=courses.course(o['venue'], o['surface'], o['distance']).track,
                          max_runners=o['field'], overseas=True, country=o['country']))
    for r in races:
        r['tier'] = racedata.tier(r['grade'])
    races.sort(key=lambda r: (r['date'], r['venue'], r['race_no']))
    return races
