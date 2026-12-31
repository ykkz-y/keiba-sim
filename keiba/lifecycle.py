"""馬の一生の節目: 1歳で馬主が決まる、2歳で競走馬登録(馬名・厩舎)。"""
import math

from . import genetics, names

TRAINER_CAP = 4   # 厩舎の規模(scale)あたりの登録頭数の上限


def yearling_value(w, h):
    """1歳馬の評価額(万円)。血統と、馬体を見た印象(本当の素質+ノイズ)で値踏みする。"""
    sire = w.horses.get(h.sire_id)
    fee = (sire.stud_fee if sire and sire.stud_fee else 50)
    looks = (genetics.rating(h.pot, None, '芝' if h.pot['turf'] >= h.pot['dirt'] else 'ダ', h.pot['dist']) - 50) / 10
    looks += w.rng.gauss(0, 0.8)
    v = fee * 2.2 * math.exp(0.35 * looks) + 300
    return int(round(v, -1))


def assign_owners(w, yearlings):
    """1歳馬の馬主を決める。評価額の高い馬から、規模の大きい馬主ほど取りやすい。"""
    rng = w.rng
    owners = [p for p in w.people_of('owner')]
    weights = [p.scale for p in owners]
    big = [p for p in owners if p.prefix]
    for h in yearlings:
        h.value = yearling_value(w, h)
    yearlings = [h for h in yearlings if h.owner_id is None]   # 当歳のうちにセリで買われた馬はそのまま
    yearlings = sorted(yearlings, key=lambda h: -h.value)
    n = len(yearlings)
    for i, h in enumerate(yearlings):
        top = i < n * 0.25
        if top and rng.random() < 0.7:
            o = rng.choices(big, weights=[p.scale * (1 + p.skill / 50) for p in big])[0]
        else:
            o = rng.choices(owners, weights=weights)[0]
        h.owner_id = o.id
        h.dirty = True


def register(w, horses):
    """2歳になった馬を競走馬登録する(馬名・厩舎)。"""
    rng = w.rng
    trainers = w.jra_people('trainer')
    tw = [math.exp((t.skill - 50) / 12) * t.scale for t in trainers]
    # 1厩舎が抱えられる頭数には上限がある(馬房数×4。実際の JRA でも多くて100頭ほど)
    held = {}
    for x in w.horses.values():
        if x.status == 'racing' and x.trainer_id:
            held[x.trainer_id] = held.get(x.trainer_id, 0) + 1
    room = [max(0, t.scale * TRAINER_CAP - held.get(t.id, 0)) for t in trainers]
    for h in horses:
        o = w.people.get(h.owner_id)
        prefix = o.prefix if o and o.prefix and rng.random() < 0.85 else None
        if not h.name:
            w.set_name(h, names.make_horse_name(rng, w.used_names, prefix))
        big = o and o.prefix   # 大馬主は腕の良い厩舎に預けやすい
        wts = [(x * x if big else x) * (r > 0) for x, r in zip(tw, room)]
        if not any(wts):
            wts = tw
        i = rng.choices(range(len(trainers)), weights=wts)[0]
        t = trainers[i]
        room[i] -= 1
        h.trainer_id = t.id
        h.status = 'racing'
        h.cls = 'newcomer'
        h.dirty = True
        if rng.random() < 0.08 and h.sex == '牡':
            h.tmp['geld_later'] = True
