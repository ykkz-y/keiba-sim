"""週ごとの進行: 番組 → 出走馬の決定 → 騎手 → 斤量・オッズ → レース → 成績の反映。

年の始め(1週目の前)に誕生・1歳馬の馬主決め・2歳馬の登録・人の入れ替え、
10週目に種付け、36週目に3歳未勝利馬の移籍、年の終わりに引退・種牡馬/繁殖入りを行う。
"""
import datetime
import math
import random
import statistics

from . import (awards, breeding, courses, fanvote, hof, imports, lifecycle, local, market, mating, names, names_en, overseas,
               program, race, rotation)
from .genetics import clamp
from .model import Person

EAST = {'札幌', '函館', '福島', '新潟', '東京', '中山'}
CLASS_ORDER = ['newcomer', 'maiden', '1win', '2win', '3win', 'open']
FILL_MARGIN = {'G1': 6, 'G2': 7, 'G3': 8}
PRESTIGE = {'G1': 1.2, 'G2': 0.5, 'G3': 0.3}
GRADE_LEVEL = {'G1': 14, 'G2': 11, 'G3': 9.5, 'L': 8, 'OP': 7}
CLASS_LEVEL = {'newcomer': 0, 'maiden': 0, '1win': 1.5, '2win': 3.5, '3win': 5.5, 'open': 7}
PRIZE_SHARE = (1.0, 0.4, 0.25, 0.15, 0.1)
JRA_SHARE = 0.70          # 2歳で JRA に登録される割合(残りは地方)
ODDS_TEMP = 2.8              # オッズの付き方(大きいほど人気が割れる)
ODDS_FLOOR = 0.015        # 全体の票のうち、全馬に均等に入る割合
REST_MULT = 1.2          # レース後の休養の長さの倍率(大きいほど1頭あたりの出走が減り、頭数が減る)
ENTRY_SKIP = 0.12        # 出走できる週でも、調整が合わず見送る確率(大きいほど1頭あたりの出走が減り、頭数が減る)
MAIDEN_END_WEEK = 36


def aw(year, week):
    """通算週。"""
    return year * 60 + week


def frac_age(h, year, week):
    return year - h.birth_year + (week - 0.5) / 52


# ---- 年の始め -----------------------------------------------------------------

def new_year(w):
    y = w.year
    rng = w.rng
    w.program = program.build_year(y, random.Random((w.seed or 0) * 1000 + y))
    foals = breeding.births(w, y)
    breeding.update_drift(w, foals)
    # 日本の生産馬だけ(外国馬は overseas.py で別に扱う)
    # 1歳馬: 一部はセリに上場し(夏〜秋に馬主が決まる)、残りは年明けに馬主が決まる
    lifecycle.assign_owners(w, market.new_year(w, y, [h for h in w.horses.values() if h.birth_year == y - 1
                                                      and h.status == 'foal' and not h.country]))
    two = [h for h in w.horses.values() if h.birth_year == y - 2 and h.status == 'foal' and not h.country]
    two.sort(key=lambda h: -(h.value or 0) - rng.gauss(0, 300))
    n_jra = int(len(two) * JRA_SHARE)
    local.ensure_people(w)
    overseas.ensure_people(w)
    overseas.ensure_world(w)
    for h in two[n_jra:]:   # JRA に登録されない馬は地方へ(強い馬は地方所属で走る)
        local.transfer(w, h, f'{y}-01-01')
    local.recruit_from_db(w)
    jra = two[:n_jra]
    lifecycle.register(w, jra)
    for h in jra:
        g = h.pot['growth']
        debut_week = int(clamp(30 + g * 22 + rng.gauss(0, 7), 23, 60))
        h.ready_at = aw(y, debut_week) if debut_week <= 52 else aw(y + 1, debut_week - 52)
        h.condition = 0.0
        h.cur_weight = int(h.pot['body'] - 22 + rng.gauss(0, 6))
    _people_turnover(w)
    w.par = statistics.median(race.core_ability(h, frac_age(h, y, 26)) for h in w.live('racing')
                              if y - h.birth_year >= 3) if w.live('racing') else 55.0
    w.con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('par', ?)", (str(w.par),))


def _people_turnover(w):
    rng = w.rng
    y = w.year
    for p in w.people_of('jockey'):
        age = y - p.birth_year
        if age >= 40 and rng.random() < 0.04 * (age - 38) * (1.3 - p.skill / 100):
            p.active = 0
            p.to_year = y
            p.dirty = True
    for p in w.people_of('trainer'):
        if y - p.birth_year >= 70:   # JRA の調教師は70歳定年
            p.active = 0
            p.to_year = y
            p.dirty = True
            succ = _new_trainer(w, p.region)
            for h in w.live('racing'):
                if h.trainer_id == p.id:
                    h.trainer_id = succ.id
                    h.dirty = True
    while len(w.jra_people('jockey')) < 150:
        f = rng.random() < 0.08
        w.add_person(Person(kind='jockey', name=names.make_person_name(rng, f), sex='女' if f else '男',
                            birth_year=y - 18, region=rng.choice(['美浦', '栗東']),
                            skill=round(rng.gauss(44, 11), 1), from_year=y))
    # 騎手は20代で伸び、30代後半から衰える
    for p in w.people_of('jockey'):
        age = y - p.birth_year
        p.skill = round(p.skill + (0.8 if age < 27 else 0.2 if age < 36 else -0.5) + rng.gauss(0, 0.8), 1)
        p.dirty = True


def _new_trainer(w, region):
    rng = w.rng
    age = rng.randint(35, 50)
    if region in names_en.COUNTRY_CODE:   # 外国の厩舎は外国人が継ぐ
        kana, en = names_en.make_person_name(rng)
        return w.add_person(Person(kind='trainer', name=kana, name_en=en, sex='男', birth_year=w.year - age,
                                   region=region, skill=round(rng.gauss(58, 8), 1), scale=30, from_year=w.year))
    return w.add_person(Person(kind='trainer', name=names.make_person_name(rng), sex='男',
                               birth_year=w.year - age, region=region, skill=round(rng.gauss(48, 10), 1),
                               scale=rng.randint(14, 22), from_year=w.year))


# ---- 出走馬の決定 ---------------------------------------------------------------

CLASS_RANK = {'newcomer': 0, 'maiden': 0, '1win': 1, '2win': 2, '3win': 3, 'open': 4}
UP_PENALTY = 0.4   # 格上挑戦は除外されやすく相手も強いので、よほど見込みがあるときだけ


def is_up(h, r):
    """このレースが格上挑戦になるか(本来のクラスより上の条件)。"""
    if r['cls'] in ('newcomer', 'maiden') or h.cls == 'newcomer':
        return False
    return CLASS_RANK[r['cls']] > CLASS_RANK[h.cls] and not (r['cls'] == 'open' and _eligible(h, r, 0, age_ok=True))


def _eligible(h, r, age_y, up=False, age_ok=False):
    """出走できるか。up=True なら格上挑戦(本来より上のクラス)も認める。未出走馬の格上挑戦はない。"""
    a = r['age']
    if not age_ok:
        if a == '2' and age_y != 2 or a == '3' and age_y != 3:
            return False
        if a == '3+' and age_y < 3 or a == '4+' and age_y < 4:
            return False
    if r['sex'] == '牝' and h.sex != '牝':
        return False
    c = r['cls']
    hc = h.cls
    if c == 'newcomer':
        return h.starts == 0
    if c == 'maiden':
        return hc in ('newcomer', 'maiden')
    if up and hc != 'newcomer' and CLASS_RANK[c] > CLASS_RANK[hc]:
        return True
    if c in ('1win', '2win', '3win'):
        return hc == c
    # オープン
    if a in ('2', '3') and r['tier']:
        return hc in ('1win', '2win', '3win', 'open') or (a == '2' and hc in ('newcomer', 'maiden') and h.wins)
    return hc == 'open' or (hc == '3win' and r['tier'] in ('', 'OP', 'L', 'G3'))


def _entry_margin(r):
    """G1 に申し込める実力の下限(必要な実力からどこまで下を許すか)。
    クラシックは多少足りなくても出たい。長距離戦は層が薄いので格下にも出番がある。"""
    m = 5
    if r['age'] == '3':
        m = 12
    elif r['age'] == '2':
        m = 8
    if r['distance'] >= 3000:
        m += 4
    return m


def _age_allowance(r):
    """若い馬だけのレースは、成長途中なので必要な実力の目安を下げる。"""
    if r['age'] == '2':
        return 8
    if r['age'] == '3':
        return 4 if r['week'] <= 22 else 2
    return 0


def _level(r):
    return GRADE_LEVEL.get(r['tier'], CLASS_LEVEL[r['cls']])


def _horse_keys(h, age_y):
    """この馬が出られる可能性のある (年齢条件, 性別条件, クラス) の組。"""
    ages = {2: ['2'], 3: ['3', '3+']}.get(age_y, ['3+', '4+'])
    sexes = ['', '牝'] if h.sex == '牝' else ['']
    cls = {'newcomer': ['newcomer', 'maiden'], 'maiden': ['maiden', '1win', '2win', '3win', 'open'],
           '1win': ['1win', '2win', '3win', 'open'], '2win': ['2win', '3win', 'open'], '3win': ['3win', 'open'],
           'open': ['open']}[h.cls]   # 本来のクラスより上は格上挑戦
    return [(a, s, c) for a in ages for s in sexes for c in cls]


def choose_entries(w, races):
    """今週のレースの出走馬を決める。races の各要素に 'entries'(馬のリスト)を入れる。"""
    rng = w.rng
    y, wk = w.year, w.week
    now = aw(y, wk)
    by_key = {}
    for r in races:
        r['applicants'] = []
        r['_course'] = courses.course(r['venue'], r['surface'], r['distance'])
        r['_need'] = w.par + _level(r) - _age_allowance(r)
        r['_lp'] = math.log(r['prize'] + 100)
        by_key.setdefault((r['age'], r['sex'], r['cls']), []).append(r)
    for h in w.live('racing'):
        h.tmp['up'] = False   # 格上挑戦の印は、その週のレースが終わるまで残す
    ready = [h for h in w.live('racing') if (h.ready_at or 0) <= now]
    second = {}
    east_tr = {p.id for p in w.people_of('trainer') if p.region == '美浦'}
    for h in ready:
        age_y = y - h.birth_year
        age = frac_age(h, y, wk)
        core = race.core_ability(h, age)
        east = h.trainer_id in east_tr
        if rotation.is_top(w, h, core):   # 重賞級は目標レースに向けて使う
            act, tr = rotation.plan(w, h, races, core, lambda rr: w.par + _level(rr) - _age_allowance(rr))
            if act == 'wait':
                continue
            if act == 'enter' and _eligible(h, tr, age_y):
                h.tmp['est'] = core + race.aptitude(h, tr['_course'], '良', age)
                tr['applicants'].append(h)
                continue
        opts = []
        apt_cache = {}
        for key in _horse_keys(h, age_y):
            for r in by_key.get(key, ()):
                if r.get('overseas') or not _eligible(h, r, age_y, up=True):
                    continue   # 海外遠征は目標レースとしてだけ決める
                up = is_up(h, r)
                if up and core < r['_need'] - 1:
                    continue   # 格上挑戦は、力の足りている馬だけが考える
                c = r['_course']
                ck = (c.venue, c.surface, c.distance)
                if ck not in apt_cache:
                    apt_cache[ck] = race.aptitude(h, c, '良', age) + rng.gauss(0, 1.5)
                est = core + apt_cache[ck]
                if r['tier'] == 'G1' and est < r['_need'] - _entry_margin(r):
                    continue   # G1 は勝負になる見込みのある馬だけが申し込む
                if r['tier'] in ('G1', 'G2') and r['age'] not in ('2', '3') and not rotation.in_band(w, h, r, 1.5):
                    continue   # 古馬の大レースに、見立てと大きく違う距離で挑むことはしない
                home = east == (r['venue'] in EAST) or r['venue'] in ('札幌', '函館')
                win_chance = 1 / (1 + math.exp(-(est - r['_need']) / 2.0))
                score = win_chance * r['_lp'] + (0.35 if home else -0.6)
                if r['tier'] in ('G1', 'G2', 'G3'):
                    score += 0.4 * win_chance * (3 if r['tier'] == 'G1' else 1)
                    if est >= r['_need'] - 7:   # 大レースに出ること自体の名誉
                        score += PRESTIGE[r['tier']]
                # 実績のある馬場を替えない
                same = h.runs_turf if r['surface'] == '芝' else h.runs_dirt
                other = h.runs_dirt if r['surface'] == '芝' else h.runs_turf
                if h.cls in ('open', '3win', '2win') and other >= 2 and not same:
                    score -= 2.5
                elif same and other:
                    rs = h.rating_turf if r['surface'] == '芝' else h.rating_dirt
                    ro = h.rating_dirt if r['surface'] == '芝' else h.rating_turf
                    if rs < ro - 3:
                        score -= 0.8
                # G1馬は G1・G2 を使う
                if h.g1_wins and r['tier'] not in ('G1', 'G2'):
                    score -= 1.0
                if h.sex == '牝':   # 牝馬は牝馬限定戦を好み、混合の重賞はよほど強くないと避ける
                    if r['sex'] == '牝':
                        score += 0.3
                    elif r['tier'] and win_chance < 0.5:
                        score -= 2.5
                if up:
                    score -= UP_PENALTY
                pen = rotation.dist_penalty(w, h, r)   # 厩舎の見立て距離から離れたレースは避ける
                opts.append((score - pen + rng.gauss(0, 0.25), r, est, pen))
        if not opts:
            continue
        opts.sort(key=lambda x: -x[0])
        best = opts[0]
        if best[0] < 0:   # 割に合うレースがない週は見送る
            continue
        # 距離の合うレースがない週は、合うレースが来るまで待つ(最大6週)
        if best[3] > 1.0 and h.tmp.get('dwait', 0) < 6 and rng.random() < 0.85:
            h.tmp['dwait'] = h.tmp.get('dwait', 0) + 1
            continue
        h.tmp['dwait'] = 0
        # 調整が合わず見送ることもある
        if rng.random() < ENTRY_SKIP:
            continue
        h.tmp['est'] = best[2]
        h.tmp['up'] = is_up(h, best[1])
        best[1]['applicants'].append(h)
        if len(opts) > 1:
            second[h.id] = opts[1][1]
    _fill_graded(w, races, now)
    # 定員オーバーは除外(重賞は賞金順、他は除外回数を優先して抽選)
    leftover = []
    for r in races:
        ap = r['applicants']
        cap = r['max_runners']
        if len(ap) > cap:
            if r['tier'] in ('G1', 'G2', 'G3'):
                ap.sort(key=lambda h: -(h.earnings + rng.random()))
                ap.sort(key=lambda h: bool(h.tmp.get('up')))   # 格上挑戦の馬から除外される
                ap.sort(key=lambda h: not fanvote.priority(w, h, r))   # ファン投票の上位は優先出走
            else:
                ap.sort(key=lambda h: -(h.tmp.get('excluded', 0) * 10 + rng.random()))
                ap.sort(key=lambda h: bool(h.tmp.get('up')))   # 格上挑戦の馬から除外される
            for h in ap[cap:]:
                h.tmp['excluded'] = h.tmp.get('excluded', 0) + 1
                h.target = None
                leftover.append(h)
            del ap[cap:]
    # 交流重賞: JRA所属馬は出走枠まで(賞金順)、残りは地方所属馬
    for r in races:
        if not r.get('koryu'):
            continue
        ap = r['applicants']
        if len(ap) > r['jra_slots']:
            ap.sort(key=lambda h: -(h.earnings + rng.random()))
            ap.sort(key=lambda h: bool(h.tmp.get('up')))   # 格上挑戦の馬から除外される
            for h in ap[r['jra_slots']:]:
                h.target = None
                leftover.append(h)
            del ap[r['jra_slots']:]
        ap += local.entries(w, r, r['max_runners'] - len(ap), now)
    # 来日する外国馬(ジャパンCなど)。定員を超えるときは賞金の少ない日本馬が除外される
    for r in races:
        vis = overseas.visitors(w, r, now) if not r.get('overseas') and not r.get('koryu') else []
        if vis:
            ap = r['applicants']
            room = r['max_runners'] - len(vis)
            if len(ap) > room:
                ap.sort(key=lambda h: -(h.earnings + rng.random()))
                ap.sort(key=lambda h: bool(h.tmp.get('up')))   # 格上挑戦の馬から除外される
                for h in ap[room:]:
                    h.target = None
                    leftover.append(h)
                del ap[room:]
            ap += vis
    # 海外: 日本馬は1レース4頭まで(賞金順)、残りは外国馬
    for r in races:
        if not r.get('overseas'):
            continue
        ap = r['applicants']
        if len(ap) > overseas.JP_PER_RACE:
            ap.sort(key=lambda h: -(h.earnings + rng.random()))
            ap.sort(key=lambda h: bool(h.tmp.get('up')))   # 格上挑戦の馬から除外される
            for h in ap[overseas.JP_PER_RACE:]:
                h.target = None
                leftover.append(h)
            del ap[overseas.JP_PER_RACE:]
        ap += overseas.foreign_entries(w, r, r['max_runners'] - len(ap), now)
    # 頭数の少ないレースには第2希望の馬を回す
    for h in leftover:
        r2 = second.get(h.id)
        if r2 is not None and not r2.get('koryu') and not r2.get('overseas') and len(r2['applicants']) < min(10, r2['max_runners']):
            r2['applicants'].append(h)
    _fill_small(w, races, now)
    for r in races:
        r['entries'] = r.pop('applicants')
        for h in r['entries']:
            h.tmp['excluded'] = 0
            h.tmp['waited'] = 0
            h.tmp['up'] = is_up(h, r)   # 除外されて別のレースに回った馬もいるので、出るレースで付け直す


def _fill_small(w, races, now):
    """頭数が5頭に満たない条件戦には、今週まだ出ない出走可能な馬に声をかける(不成立を減らす)。"""
    small = [r for r in races if not r['tier'] and not r.get('koryu') and not r.get('overseas')
             and len(r['applicants']) < 5]
    if not small:
        return
    rng = w.rng
    y, wk = w.year, w.week
    entered = {h.id for r in races for h in r['applicants']}
    pool = [h for h in w.live('racing') if (h.ready_at or 0) <= now + 1 and h.id not in entered
            and not h.target]
    for r in small:
        cands = []
        for h in pool:
            if h.id in entered or not _eligible(h, r, y - h.birth_year):
                continue
            age = frac_age(h, y, wk)
            est = race.core_ability(h, age) + race.aptitude(h, r['_course'], '良', age) + rng.gauss(0, 2)
            cands.append((est, h))
        cands.sort(key=lambda x: -x[0])
        for est, h in cands[:8 - len(r['applicants'])]:
            h.tmp['est'] = est
            r['applicants'].append(h)
            entered.add(h.id)


def _fill_graded(w, races, now):
    """重賞の出走予定が少ないときは、出走できる馬に声をかけて頭数をそろえる。"""
    y, wk = w.year, w.week
    graded = [r for r in races if r['tier'] in ('G1', 'G2', 'G3') and not r.get('overseas')]
    if not graded:
        return
    in_graded = {h.id for r in graded for h in r['applicants']}
    where = {h.id: r for r in races for h in r['applicants']}
    pool = [h for h in w.live('racing') if (h.ready_at or 0) <= now + 2 and h.id not in in_graded]
    for r in sorted(graded, key=lambda r: -GRADE_LEVEL[r['tier']]):
        want = r['max_runners'] if r['tier'] == 'G1' else min(12, r['max_runners'])
        if r.get('koryu'):
            want = r['jra_slots']
        classic = r['age'] == '3' and r['tier'] == 'G1'   # クラシックは距離が多少合わなくても出る
        stayer = r['distance'] >= 3000                      # 長距離戦は距離の合う馬が少ない
        _fill_one(w, r, pool, in_graded, where, gate=True, target=want,
                  scale=2.5 if classic else 2.0 if stayer else 1.0)
        if r['tier'] in ('G1', 'G2'):   # 少なすぎるときは距離の範囲を段階的に広げて声をかける
            floor = 14 if stayer and r['tier'] == 'G1' else 10   # 長距離G1は距離不安の馬も出てくる
            for sc in (1.5, 2.5):
                _fill_one(w, r, pool, in_graded, where, gate=False, target=min(floor, want), scale=sc)
        if r['tier'] == 'G1' and not r.get('koryu'):   # G1 は不成立にしない
            _fill_one(w, r, pool, in_graded, where, gate=False, target=8, scale=99)


def _fill_one(w, r, pool, in_graded, where, gate, target, scale=1.0):
    y, wk = w.year, w.week
    need = target - len(r['applicants'])
    if need <= 0:
        return
    cands = []
    for h in pool:
        if h.id in in_graded:
            continue
        if h.target and h.target.split(':', 2)[2] != r['name']:
            continue   # 別の目標がある馬は呼ばない
        if not rotation.in_band(w, h, r, scale):
            continue   # 厩舎の見立てと違う距離の馬は呼ばない
        age_y = y - h.birth_year
        if not _eligible(h, r, age_y):
            continue
        if h.sex == '牝' and r['sex'] != '牝' and w.rng.random() < 0.9:
            continue
        age = frac_age(h, y, wk)
        est = race.core_ability(h, age) + race.aptitude(h, r['_course'], '良', age) + w.rng.gauss(0, 1.5)
        cands.append((est, h))
    if gate and cands:
        # 勝負にならない馬には声をかけない。層の薄いレース(長距離など)は出走予定馬の水準に合わせて下げる
        line = r['_need'] - FILL_MARGIN[r['tier']] - (_entry_margin(r) - 5 if r['tier'] == 'G1' else 0)
        top = max([e for e, _h in cands] + [h.tmp.get('est', -99) for h in r['applicants']])
        line = min(line, top - (12 if r['distance'] >= 3000 else 9))
        cands = [c for c in cands if c[0] >= line]
    # 候補が多いときは獲得賞金の多い馬から(収得賞金順の出走に近づける)
    cands.sort(key=lambda x: -x[0])
    cands = cands[:need * 2]
    cands.sort(key=lambda x: -x[1].earnings)
    for est, h in cands[:need]:
        old = where.pop(h.id, None)
        if old is not None:
            old['applicants'].remove(h)
        h.tmp['est'] = est
        r['applicants'].append(h)
        in_graded.add(h.id)


# ---- 騎手 -----------------------------------------------------------------------

# 強い馬から順に、腕の良い騎手へこの確率で声をかける(高いほど上位騎手に良い馬が集まる)
JOCKEY_PICK = 0.3
# 上位騎手でも1日に乗れる数には限りがある(全レース騎乗はしない)
JOCKEY_REST = 0.35


def assign_jockeys(w, races_by_venue):
    """週末ごとに騎手の参戦場を決め、レースごとに騎乗馬を割り振る。"""
    rng = w.rng
    venues = list(races_by_venue)
    jockeys = w.jra_people('jockey')
    at = {v: [] for v in venues}
    best_grade = {v: max((GRADE_LEVEL.get(r['tier'], 0) for r in rs), default=0) for v, rs in races_by_venue.items()}
    for j in jockeys:
        wts = []
        for v in venues:
            home = (j.region == '美浦') == (v in EAST) or v in ('札幌', '函館')
            wts.append((3.0 if home else 1.0) * (1 + best_grade[v] / 14 * max(0, j.skill - 50) / 10))
        at[rng.choices(venues, weights=wts)[0]].append(j)
    for v, rs in races_by_venue.items():
        pool = sorted(at[v], key=lambda j: -j.skill)
        for r in rs:
            used = {x.id for x in pool if rng.random() < JOCKEY_REST}   # このレースは乗らない騎手
            ents = sorted(r['entries'], key=lambda h: -h.tmp.get('est', 0))
            for h in ents:
                j = None
                if h.country:   # 来日した外国馬はその国の騎手
                    fj = [p for p in w.people.values() if p.kind == 'jockey' and p.active
                          and p.region == ('香' if h.country == '香' else h.country) and p.id not in used]
                    if fj:
                        j = rng.choice(fj)
                        used.add(j.id)
                        h.tmp['jockey'] = j
                        continue
                lj = h.last_jockey
                if lj and any(x.id == lj for x in pool) and lj not in used and rng.random() < 0.75:
                    j = w.people[lj]
                else:
                    for x in pool:
                        if x.id not in used and rng.random() < JOCKEY_PICK:
                            j = x
                            break
                    if j is None:
                        j = next((x for x in pool if x.id not in used), None)
                if j is None:   # 騎手が足りない場合は他場から
                    j = rng.choice([x for x in jockeys if x.id not in used])
                used.add(j.id)
                h.tmp['jockey'] = j


def _assign_koryu_jockeys(w, races):
    """交流重賞の騎手: JRA所属馬は主戦か腕の良いJRA騎手、地方所属馬はその場の地方騎手。"""
    rng = w.rng
    jra = sorted(w.jra_people('jockey'), key=lambda j: -j.skill)
    for r in races:
        used = set()
        for h in sorted(r['entries'], key=lambda h: -h.tmp.get('est', 0)):
            j = None
            if h.status == 'local':
                tr = w.people.get(h.trainer_id)
                pool = [p for p in w.people.values() if p.kind == 'jockey' and p.active
                        and p.region == (tr.region if tr else r['venue']) and p.id not in used]
                pool = pool or [p for p in w.people.values() if p.kind == 'jockey' and p.active
                                and p.region in courses.NAR_VENUES and p.id not in used]
                j = rng.choice(pool) if pool else None
            else:
                if h.last_jockey and h.last_jockey not in used and h.last_jockey in w.people and rng.random() < 0.8:
                    j = w.people[h.last_jockey]
                else:
                    j = next((x for x in jra[:40] if x.id not in used and rng.random() < 0.3), None)
            if j is None:
                j = rng.choice([x for x in jra if x.id not in used])
            used.add(j.id)
            h.tmp['jockey'] = j


def _assign_overseas_jockeys(w, races):
    """海外レースの騎手: 日本馬は主戦のJRA騎手、外国馬はその国の騎手。"""
    rng = w.rng
    jra = sorted(w.jra_people('jockey'), key=lambda j: -j.skill)
    by_c = {}
    for p in w.people.values():
        if p.kind == 'jockey' and p.active and p.region in ('英', '愛', '仏', '米', '豪', '香'):
            by_c.setdefault(p.region, []).append(p)
    host = {'香港': '香', 'UAE': '英', 'サウジ': '米'}
    for r in races:
        used = set()
        for h in sorted(r['entries'], key=lambda h: -h.tmp.get('est', 0)):
            if h.country:
                c = host.get(r['country'], r['country']) if overseas.region_of(h.country) in ('欧', '香')                     and r['country'] in ('英', '愛', '仏', '香港') else h.country
                pool = [p for p in by_c.get(c, []) + by_c.get(h.country, []) if p.id not in used]                     or [p for ps in by_c.values() for p in ps if p.id not in used]                     or [p for p in jra if p.id not in used]
                j = rng.choice(pool)
            else:
                j = w.people.get(h.last_jockey) if h.last_jockey in w.people and h.last_jockey not in used else None
                j = j or next((x for x in jra if x.id not in used), None)
            used.add(j.id)
            h.tmp['jockey'] = j


# ---- 斤量・オッズ ----------------------------------------------------------------

def impost(r, h, age_y, week, field_est=None, own_est=None):
    female = h.sex == '牝'
    rule = r['weight']
    if r['age'] == '2':
        base = 55 - female
    elif r['age'] == '3':
        base = 57 - 2 * female
    else:
        base = 58 - 2 * female
        if age_y == 3:
            base -= 3 if week <= 35 else 2 if week <= 48 else 1
    if rule == '別定':
        base += min(2, h.grade_wins) + (1 if h.g1_wins else 0) if r['age'] not in ('2',) else 0
    elif rule == 'ハンデ' and field_est is not None:
        base = clamp(round((55 + (own_est - field_est) * 0.45) * 2) / 2, 50, 59.5)
        base -= 2 * female if r['sex'] != '牝' else 0
    return base


def _record_prior(w, h):
    """成績(クラス・重賞勝ち)から見た格。"""
    return w.par + CLASS_LEVEL[h.cls] + 1.5 * min(h.g1_wins, 3) + 0.4 * min(h.grade_wins, 6)


def public_rating(w, h, r, age):
    """世間(ファン・ハンデキャッパー)の見立て。

    走破タイムから作った指数(出走数が少ないうちは割り引く)と、成績から見た格を合わせる。
    """
    rng = w.rng
    prior = _record_prior(w, h)
    if not (h.runs_turf or h.runs_dirt):
        if h.starts:
            _init_rating(w, h, prior)
        else:          # 新馬: 血統と調教の気配からの控えめな見込み
            core = race.core_ability(h, age)
            return w.par - 6 + 0.35 * (core - w.par) + rng.gauss(0, 2.0)
    if r['surface'] == '芝':
        fig, n = (h.rating_turf, h.runs_turf) if h.runs_turf else (h.rating_dirt - 5, 1)
    else:
        fig, n = (h.rating_dirt, h.runs_dirt) if h.runs_dirt else (h.rating_turf - 5, 1)   # 初めての馬場は割り引く
    n = min(n, 6)
    base = (n * fig + 3 * prior) / (n + 3)
    c = r['_course']
    p = h.pot
    apt = race.aptitude(h, c, '良', age) - ((p['turf'] if c.surface == '芝' else p['dirt']) - 50) * race.SURFACE_W
    base += 0.4 * apt          # 距離・コース適性は半分ほど見抜かれる
    if w.year - h.birth_year <= 3:
        base += 1.0            # 若駒の上積み期待
    base += _form_bonus(h)     # 直近の着順(ファンは着順を重く見る)
    if h.last_race:            # 長期休養明けは割り引かれる
        weeks = (datetime.date.fromisoformat(r['date']) - datetime.date.fromisoformat(h.last_race)).days // 7
        if weeks >= 20:
            base -= 1.5
    return base


_FORM_SCORE = {1: 2.0, 2: 1.2, 3: 0.6, 4: 0.0, 5: 0.0}


def _form_bonus(h):
    if not h.form:
        return 0.0
    fins = [int(x) for x in h.form.split(',')][:3]
    wts = (0.5, 0.3, 0.2)
    return sum(wt * _FORM_SCORE.get(f, -0.6 if f < 10 else -1.2) for wt, f in zip(wts, fins))


def _push_form(h, finish):
    fins = [str(finish or 18)] + (h.form.split(',') if h.form else [])
    h.form = ','.join(fins[:5])


def _init_rating(w, h, prior):
    """評価値をまだ持たない馬(古いセーブ・前史の馬)の初期値。

    DB に残る過去のレース結果から指数を計算し直す。記録がなければ成績の格から作る
    (本当の能力は使わない)。
    """
    rows = w.con.execute(
        'SELECT c.venue, c.surface, c.distance, c.going, r.time, r.impost, r.finish FROM result r '
        'JOIN race c ON c.id=r.race_id WHERE r.horse_id=? ORDER BY c.date', (h.id,)).fetchall()
    h.form = None
    for x in rows:
        _push_form(h, x['finish'])
    rows = [x for x in rows if x['time']]
    for x in rows:
        t_ref = race.ref_time(courses.course(x['venue'], x['surface'], x['distance']), x['going'])
        fig = w.par + (t_ref - x['time']) / (t_ref * race.SEC_PER_POINT) + (x['impost'] - 55) * 0.9
        _update_rating(h, x['surface'], fig)
    if not rows:
        v = prior + w.rng.gauss(0, 2.0)
        if h.pot['turf'] >= h.pot['dirt']:
            h.rating_turf, h.runs_turf = v, 1
        else:
            h.rating_dirt, h.runs_dirt = v, 1


def _update_rating(h, surface, fig):
    if surface == '芝':
        h.rating_turf = fig if not h.runs_turf else 0.6 * h.rating_turf + 0.4 * fig
        h.runs_turf = (h.runs_turf or 0) + 1
    else:
        h.rating_dirt = fig if not h.runs_dirt else 0.6 * h.rating_dirt + 0.4 * fig
        h.runs_dirt = (h.runs_dirt or 0) + 1


def _odds(rng, perceived):
    """世間の評価から単勝オッズと人気を作る。"""
    mx = max(perceived)
    ex = [math.exp((p - mx) / ODDS_TEMP) for p in perceived]
    tot = sum(ex)
    n = len(ex)
    # どの馬にも一定の票は入る(記念馬券・穴狙い)。最大でも数百倍に収まる
    share = [(1 - ODDS_FLOOR) * x / tot + ODDS_FLOOR / n for x in ex]
    odds = [max(1.0, round(0.8 / p, 1)) for p in share]
    order = sorted(range(len(odds)), key=lambda i: (odds[i], -perceived[i]))
    pop = [0] * len(odds)
    for rank, i in enumerate(order):
        pop[i] = rank + 1
    return odds, pop


# ---- 天候・馬場 -------------------------------------------------------------------

def _weather(rng, week):
    rain_p = 0.32 if 23 <= week <= 30 else 0.18
    u = rng.random()
    if 2 <= week <= 8 and u < 0.03:
        return '雪'
    if u < rain_p * 0.5:
        return '雨'
    if u < rain_p:
        return '小雨'
    return '曇' if u < rain_p + 0.3 else '晴'


def _going(rng, weather):
    p = {'晴': (0.88, 0.1, 0.02, 0.0), '曇': (0.75, 0.18, 0.06, 0.01), '小雨': (0.35, 0.4, 0.2, 0.05),
         '雨': (0.05, 0.25, 0.4, 0.3), '雪': (0.1, 0.3, 0.4, 0.2)}[weather]
    return rng.choices(['良', '稍重', '重', '不良'], weights=p)[0]


# ---- 1週間 -------------------------------------------------------------------------

def advance_week(w, detail=True):
    finish_week(w, prepare_week(w), detail)


def prepare_week(w):
    """週の前半: 出走馬と騎手を決める(まだ走らせない)。"""
    rng = w.rng
    if w.week == 0:
        new_year(w)
        w.week = 1
    y, wk = w.year, w.week
    races = [r for r in w.program if r['week'] == wk]
    if any(r.get('koryu') for r in races):   # 年の途中から始めたセーブでも地方所属馬がいるように
        local.ensure_people(w)
        local.recruit_from_db(w)
    if any(r.get('overseas') or r['name'] in overseas.INVITE for r in races):   # 同じく外国馬の世界も
        overseas.ensure_people(w)
        overseas.ensure_world(w)
    if races:
        choose_entries(w, races)
    by_date_venue = {}
    for r in races:
        by_date_venue.setdefault(r['date'], {}).setdefault(r['venue'], []).append(r)
    for date in sorted(by_date_venue):
        venues = by_date_venue[date]
        jra_venues = {v: rs for v, rs in venues.items() if v in courses.VENUES}
        if jra_venues:
            assign_jockeys(w, jra_venues)
        for v, rs in venues.items():
            if v in courses.OVERSEAS_VENUES:
                _assign_overseas_jockeys(w, rs)
            elif v not in courses.VENUES:
                _assign_koryu_jockeys(w, rs)
    return dict(year=w.year, week=w.week, races=races, by_date_venue=by_date_venue)


def finish_week(w, pend, detail=True):
    """週の後半: レースを走らせ、週の終わりの処理をする。"""
    rng = w.rng
    y, wk = pend['year'], pend['week']
    by_date_venue = pend['by_date_venue']
    for date in sorted(by_date_venue):
        venues = by_date_venue[date]
        for v, rs in venues.items():
            weather = _weather(rng, wk)
            going = {'芝': _going(rng, weather), 'ダ': _going(rng, weather)}
            if v in courses.EUROPE:   # 欧州の芝は渋りやすい
                going['芝'] = rng.choices(['良', '稍重', '重', '不良'], weights=(0.35, 0.3, 0.25, 0.1))[0]
            for r in rs:
                if len(r['entries']) < 5:   # 不成立。出走予定馬は翌週以降に回る
                    continue
                _run_one(w, r, weather, going[r['surface']], detail)
    _weekly_upkeep(w)
    market.weekly(w, wk)   # セリ・庭先の売却など
    mating.weekly(w, wk)   # 種付け(3月上旬)と再種付け(4月中旬)
    fanvote.weekly(w, wk)  # 宝塚記念・有馬記念のファン投票(中間発表・最終結果)
    if wk == MAIDEN_END_WEEK:
        _maiden_transfer(w)
    w.week += 1
    if w.week > program.weeks_in_year(y) or w.week > 52:
        year_end(w)
        w.year += 1
        w.week = 0
    w.flush()


def _run_one(w, r, weather, going, detail):
    rng = w.rng
    y, wk = w.year, w.week
    now = aw(y, wk)
    hs = r['entries']
    rng.shuffle(hs)
    n = len(hs)
    # 枠番: 8枠。頭数が8を超えると外枠から2頭ずつ
    frames = _frames(n)
    if '_course' not in r:
        r['_course'] = courses.course(r['venue'], r['surface'], r['distance'])
    pub = {h.id: public_rating(w, h, r, frac_age(h, y, wk)) for h in hs}
    field_pub = statistics.median(pub.values())
    entries = []
    for i, h in enumerate(hs):
        age_y = y - h.birth_year
        j = h.tmp['jockey']
        tr = w.people.get(h.trainer_id)
        iv = None
        if h.last_race:
            iv = (datetime.date.fromisoformat(r['date']) - datetime.date.fromisoformat(h.last_race)).days // 7
        diff = int(round(rng.gauss(0, 3.5)))
        if iv is None or iv >= 10:
            diff = int(round(rng.gauss(4, 6)))
        ideal = h.pot['body'] - (22 if age_y == 2 else 10 if age_y == 3 else 0)
        diff += int(round((ideal - (h.cur_weight or ideal)) * 0.25))
        if not h.starts:
            diff = 0
        bw = (h.cur_weight or int(ideal)) + diff
        entries.append(dict(horse=h, age=frac_age(h, y, wk), jockey=j, jockey_skill=j.skill,
                            trainer_skill=tr.skill if tr else 50, impost=impost(r, h, age_y, wk, field_pub, pub[h.id]),
                            frame=frames[i], number=i + 1, condition=h.condition or 0.0,
                            interval=iv, weight_diff=diff if h.starts else 0, body_weight=bw,
                            adj=(local.LOCAL_ADJ if h.status == 'local' else overseas.adjustment(w, h, r))
                            + (mating.LATE_ADJ if h.late and age_y == 2 else 0.0)))
    odds, pop = _odds(rng, [pub[h.id] + 1.5 * (h.condition or 0) + (e['jockey_skill'] - 50) * 0.05
                            + rng.gauss(0, 1.2) for h, e in zip(hs, entries)])
    rr = dict(r, going=going)
    results, info = race.run(rr, entries, rng, w.par, detail=detail)
    t_ref = race.ref_time(r['_course'], going)
    for res in results:
        if res.get('time'):
            fig = w.par + (t_ref - res['time']) / (t_ref * race.SEC_PER_POINT) + (res['entry']['impost'] - 55) * 0.9
            _update_rating(res['entry']['horse'], r['surface'], fig)
    cur = w.con.execute(
        'INSERT INTO race(year, week, date, day, venue, race_no, name, grade, cls, surface, distance, course, age, sex, '
        'weight_rule, prize, going, weather, field_size, laps, pace) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
        (y, wk, r['date'], r['day'], r['venue'], r['race_no'], r['name'], r['grade'], r['cls'], r['surface'],
         r['distance'], r['course'], r['age'], r['sex'], r['weight'], r['prize'], going, weather, n,
         info['laps'], info['pace']))
    race_id = cur.lastrowid
    rows = []
    for k, res in enumerate(results):
        e = res['entry']
        h = e['horse']
        fin = res.get('finish')
        prize = int(r['prize'] * PRIZE_SHARE[fin - 1]) if fin and fin <= 5 else 0
        rows.append((race_id, h.id, e['frame'], e['number'], e['impost'], e['jockey'].id, h.trainer_id, h.owner_id,
                     e['body_weight'], e['weight_diff'], odds[k], pop[k], fin, res['status'], res.get('time'),
                     res.get('margin'), res.get('corners'), res.get('last3f'), prize, round(h.condition or 0, 2)))
        _after_race(w, h, r, res, e, prize, now)
    w.con.executemany('INSERT INTO result VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', rows)


def _frames(n):
    if n <= 8:
        return list(range(1, n + 1))
    per = [1] * 8
    extra = n - 8
    k = 7
    while extra > 0:
        per[k] += 1
        extra -= 1
        k = k - 1 if k > 0 else 7
    out = []
    for f, c in enumerate(per):
        out += [f + 1] * c
    return out


def _after_race(w, h, r, res, e, prize, now):
    rng = w.rng
    fin = res.get('finish')
    if not h.starts:
        h.debut_date = r['date']
    h.starts += 1
    h.earnings += prize
    h.cur_weight = e['body_weight']
    h.last_race = r['date']
    h.last_jockey = e['jockey'].id
    _push_form(h, fin)
    rotation.after_race(h, r, fin, len(r['entries']))
    if fin == 1:
        h.wins += 1
        if r['tier'] in ('G1', 'G2', 'G3'):
            h.grade_wins += 1
            if r['tier'] == 'G1':
                h.g1_wins += 1
        # 勝ったレースの1つ上のクラスへ(格上挑戦で勝てば一気に上がる)
        nxt = {'newcomer': '1win', 'maiden': '1win', '1win': '2win', '2win': '3win', '3win': 'open',
               'open': 'open'}[r['cls']]
        if CLASS_RANK[nxt] > CLASS_RANK[h.cls]:
            h.cls = nxt
    elif fin == 2:
        h.seconds += 1
    elif fin == 3:
        h.thirds += 1
    if h.cls == 'newcomer':
        h.cls = 'maiden'
    # 次走までの間隔
    if h.cls == 'open':
        rest = rng.choice([3, 4, 4, 5, 6, 7, 8, 10])
        if r['tier'] == 'G1':
            rest += 1
    else:
        rest = rng.choice([3, 4, 4, 5, 5, 6, 7, 8, 10, 12])
    if r['distance'] >= 2400:
        rest += 1
    rest = max(1, int(round(rest * REST_MULT)))
    if r.get('overseas') and not h.country:
        rest += 4   # 遠征帰りは検疫と輸送の疲れ
        h.tmp['abroad_before'] = True
    h.condition = clamp((h.condition or 0) - 0.25, -1, 1)
    # 故障
    age_y = w.year - h.birth_year
    p_inj = 0.012 * (1.5 - h.pot['health'] / 100) * (1.5 if age_y >= 6 else 1.0)
    iv = e.get('interval')
    if iv is not None and iv <= 3:   # 間隔を詰めると故障しやすい
        p_inj *= 2.0 if iv <= 2 else 1.3
    if res['status'] == '中止':
        p_inj = 1.0
    if rng.random() < p_inj:
        u = rng.random()
        if u < (0.5 if res['status'] == '中止' else 0.05):
            h.status = 'retired'
            h.retire_reason = '故障'
            h.retire_date = r['date']
            h.injury = rng.choice(['屈腱炎', '骨折', '繋靭帯炎'])
            w.event(r['date'], 'retire', f'{h.name}が{h.injury}のため引退', h.id)
            breeding.retire_to_stud(w, [h], r['date'])
        elif u < 0.3:
            h.injury = rng.choice(['骨折', '屈腱炎', '剥離骨折'])
            rest += rng.randint(20, 45)
        else:
            h.injury = rng.choice(['ソエ', '捻挫', '球節炎', '筋肉痛', '挫石', '蹄の不安'])
            rest += rng.randint(6, 16)
    else:
        h.injury = None
    h.ready_at = now + rest
    h.dirty = True


def _weekly_upkeep(w):
    """調子の変化(休養中は上向く)。"""
    rng = w.rng
    now = aw(w.year, w.week)
    for h in w.live('racing'):
        c = h.condition or 0.0
        resting = (h.ready_at or 0) > now + 1
        c += rng.gauss(0, 0.1) + (0.05 if resting else 0.0) - 0.04 * c
        h.condition = round(clamp(c, -1, 1), 3)   # 調子の変化はセーブ時にまとめて書く


def _maiden_transfer(w):
    """3歳未勝利戦の終了: 勝ち上がれなかった3歳馬は地方へ移籍(一部は引退)。"""
    date = program.week_saturday(w.year, w.week).isoformat()
    for h in w.live('racing'):
        if w.year - h.birth_year == 3 and h.cls in ('newcomer', 'maiden'):
            if w.rng.random() < 0.85:
                local.transfer(w, h, date)
            else:
                h.status = 'retired'
                h.retire_reason = '引退'
                h.retire_date = date
                h.dirty = True
                if h.sex == '牝':
                    breeding.retire_to_stud(w, [h], date)


# ---- 年の終わり --------------------------------------------------------------------

def year_end(w):
    rng = w.rng
    y = w.year
    date = f'{y}-12-28'
    retirees = []
    recent = {}
    for hid, fin in w.con.execute(
            'SELECT r.horse_id, r.finish FROM result r JOIN race c ON r.race_id=c.id WHERE c.year=? '
            'ORDER BY c.date', (y,)):
        recent.setdefault(hid, []).append(fin or 18)
    g1_this_year = {hid for (hid,) in w.con.execute(
        "SELECT r.horse_id FROM result r JOIN race c ON r.race_id=c.id WHERE c.year=? AND c.grade='G1' AND r.finish=1", (y,))}
    for h in w.live('racing'):
        a = h.age(y)
        fins = recent.get(h.id, [])[-5:]
        avg = sum(fins) / len(fins) if fins else 9
        p = {2: 0.02, 3: 0.04, 4: 0.07, 5: 0.12, 6: 0.22, 7: 0.4}.get(a, 0.65)
        if h.cls in ('1win',) and a >= 5:
            p += 0.1
        if avg > 10:
            p += 0.08
        if h.cls == 'open' and avg < 5:
            p *= 0.5
        if h.sex == '牝' and a >= 4:
            p += 0.12
        if h.g1_wins and a >= 4 and h.sex != '騸':
            p += 0.25 if avg > 4 else 0.08   # 衰えてきた G1 馬は引退(種牡馬・繁殖入り)へ。勝ち続けている間は現役
        if h.id in g1_this_year and a <= 5:
            p *= 0.5   # その年に G1 を勝った馬は、まだ現役を続けることが多い
        if h.sex == '騸':
            p *= 0.7
        p += max(0, 55 - h.pot['health']) / 150
        go = rng.random() < p
        if go:
            h.retire_date = date
            low = h.cls in ('1win', '2win') and a >= 4 and avg > 7
            h.retire_reason = '地方移籍' if low and rng.random() < 0.6 else '引退'
            retirees.append(h)
        elif h.sex == '牡' and a >= 3 and h.pot['temper'] < 38 and h.grade_wins == 0 and rng.random() < 0.15:
            h.sex = '騸'
            h.dirty = True
    stud_cands = [h for h in retirees if h.retire_reason == '引退' and h.sex != '騸']
    for h in retirees:
        if h.retire_reason == '地方移籍':
            local.transfer(w, h, date)
        elif h.sex == '騸':
            h.status = 'retired'
            h.dirty = True
    local.year_end(w, date)
    overseas.year_end(w, y)
    imports.year_end(w, y)   # 大手牧場の輸入(繁殖牝馬・種牡馬)
    # 年内に故障・移籍で引退した牝馬も繁殖候補にする
    breeding.retire_to_stud(w, stud_cands, date)
    breeding.cull_breeding_stock(w, y, date)
    for _y, cat, hid, _sc in awards.compute(w.con, y):
        w.event(date, 'award', f'年度表彰 {cat}: {w.name_of(hid)}', hid)
    w.flush(full=True)
    hof.year_end(w, y, date)   # 顕彰馬(その年に引退した馬を、年度代表馬の選出のあとに判定)
    breeding.recruit_mares(w, y)
    breeding.update_stud_fees(w)
    w.prune_names()
