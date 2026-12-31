"""厩舎のローテーション(使うレースの考え方)。

- 厩舎は馬ごとに「この馬はこの距離」という見立て(target_dist)を持つ。好走した距離へ寄せ、
  凡走が続くと本来の適性の方へ少しずつ修正する。見立てから離れたレースは避ける。
- 重賞級の馬は、先の重賞から目標レース(target)を決め、それまでは待つか同じ距離帯の前哨戦を使う。
"""
import math

from . import courses, overseas, race
from .genetics import clamp

PLAN_WEEKS = 16          # 何週先まで目標を探すか
ABROAD_RATE = 0.5        # 海外を目標の候補に入れる度合い(海外志向度に掛ける)
GRADE_VALUE = {'G1': 3.0, 'G2': 1.4, 'G3': 0.9}


def trainer_dist(w, h):
    """厩舎の見立て距離。初めて使うときは本来の適性に見立ての誤差を足して作る。"""
    if h.target_dist is None:
        h.target_dist = clamp(round(h.pot['dist'] + w.rng.gauss(0, 250), -2), 1000, 3600)
        h.dirty = True
    return h.target_dist


def band(h):
    """見立て距離から何mまでを「その馬の距離」とみなすか。万能型は広い。"""
    p = h.pot
    versatile = clamp((min(p['speed'], p['stamina']) - 62) / 14, 0.0, 1.0)
    return 400 + 300 * versatile


def dist_penalty(w, h, r):
    """見立て距離から離れたレースを選びにくくする(点数の減点)。"""
    td = trainer_dist(w, h)
    over = max(0.0, abs(r['distance'] - td) - 200) / band(h)
    weight = {'newcomer': 0.4, 'maiden': 1.0, '1win': 1.4}.get(h.cls, 2.0)
    if w.year - h.birth_year == 2:
        weight *= 0.6   # 2歳はまだ距離を探っている
    return over * over * weight


def in_band(w, h, r, scale=1.25):
    """見立て距離の範囲内のレースか(重賞の頭数補充で使う)。"""
    return abs(r['distance'] - trainer_dist(w, h)) <= band(h) * scale


def after_race(h, r, finish, field):
    """レース結果で見立て距離を修正し、目標レースだったなら目標を外す。"""
    td = h.target_dist if h.target_dist is not None else h.pot['dist']
    d = r['distance']
    if finish == 1:
        td = 0.35 * td + 0.65 * d   # 勝った距離をはっきり「この馬の距離」とみなす
    elif finish and finish <= 3:
        td = 0.6 * td + 0.4 * d
    elif not finish or finish > max(5, field * 0.5):
        td = 0.85 * td + 0.15 * h.pot['dist']   # 凡走が続くと適性の方へ見直す
    h.target_dist = round(td, -1)
    if h.target and h.target.split(':', 2)[2] == r['name']:
        h.target = None


def main_surface(h):
    if h.runs_turf or h.runs_dirt:
        return '芝' if (h.runs_turf or 0) >= (h.runs_dirt or 0) else 'ダ'
    return '芝' if h.pot['turf'] >= h.pot['dirt'] else 'ダ'


def is_top(w, h, core):
    """重賞級として目標を立てて使う馬か。"""
    return h.cls == 'open' and (h.grade_wins > 0 or core > w.par + 8)


def _race_est(w, h, r, year, week):
    age = year - h.birth_year + (week - 0.5) / 52
    c = courses.course(r['venue'], r['surface'], r['distance'])
    return race.core_ability(h, age) + race.aptitude(h, c, '良', age)


def _eligible_basic(h, r, year):
    a = r['age']
    age_y = year - h.birth_year
    if a == '2' and age_y != 2 or a == '3' and age_y != 3:
        return False
    if a == '3+' and age_y < 3 or a == '4+' and age_y < 4:
        return False
    return not (r['sex'] == '牝' and h.sex != '牝')


def choose_target(w, h, need_fn):
    """先の重賞から目標を選ぶ。見つからなければ None。"""
    y, wk = w.year, w.week
    td = trainer_dist(w, h)
    bd = band(h)
    surf = main_surface(h)
    best = None
    for r in w.program:
        if not r['tier'] or r['tier'] not in GRADE_VALUE:
            continue
        if h.g1_wins and r['tier'] == 'G3':   # G1馬は G1・G2 だけを目標にする
            continue
        if not (wk <= r['week'] <= wk + PLAN_WEEKS) or r['surface'] != surf:
            continue
        if r.get('overseas'):   # 海外遠征は、実績のある馬を、海外志向の馬主・調教師が考える
            if not (h.grade_wins or h.g1_wins) or w.rng.random() > overseas.wants_abroad(w, h) * ABROAD_RATE:
                continue
        if abs(r['distance'] - td) > bd or not _eligible_basic(h, r, y):
            continue
        est = _race_est(w, h, r, y, r['week'])
        if r.get('overseas'):
            est += overseas.adjustment(w, h, r)
        need = need_fn(r)
        if est < need - 6:
            continue
        chance = 1 / (1 + math.exp(-(est - need) / 2.0))
        score = GRADE_VALUE[r['tier']] * (0.3 + chance) - 0.04 * (r['week'] - wk)
        if h.g1_wins and r['tier'] != 'G1':
            score -= 0.8
        if h.sex == '牝' and r['sex'] == '牝':
            score += 0.3
        score += w.rng.gauss(0, 0.2)
        if best is None or score > best[0]:
            best = (score, r)
    if best is None:
        return None
    r = best[1]
    h.target = f"{y}:{r['week']}:{r['name']}"
    h.dirty = True
    return r


def plan(w, h, races_week, core, need_fn):
    """重賞級の馬のこの週の行動。('enter', race) / ('wait', None) / (None, None)=通常の選び方。"""
    y, wk = w.year, w.week
    tgt = None
    if h.target:
        ty, tw, name = h.target.split(':', 2)
        ty, tw = int(ty), int(tw)
        if (ty, tw) < (y, wk) or ty != y:
            h.target = None
        else:
            tgt = (tw, name)
    if tgt is None:
        r = choose_target(w, h, need_fn)
        if r is None:
            # G1馬は目標になるレースがなければ休養(翌年の番組で改めて目標を決める)
            return ('wait', None) if h.g1_wins else (None, None)
        tgt = (r['week'], r['name'])
    tw, name = tgt
    if tw == wk:
        for r in races_week:
            if r['name'] == name:
                return 'enter', r
        h.target = None
        return None, None
    # 目標の5〜9週前なら、同じ馬場・距離帯の前哨戦(G1馬はG2、ほかはG2・G3)を使うこともある
    if 5 <= tw - wk <= 9 and w.rng.random() < 0.5:
        td = trainer_dist(w, h)
        ok = ('G2',) if h.g1_wins else ('G2', 'G3')
        preps = [r for r in races_week if r['tier'] in ok and r['surface'] == main_surface(h)
                 and abs(r['distance'] - td) <= band(h) and _eligible_basic(h, r, y)]
        if preps:
            preps.sort(key=lambda r: -({'G2': 3, 'G3': 2, 'L': 1}.get(r['tier'], 0) + w.rng.random()))
            return 'enter', preps[0]
    return 'wait', None
