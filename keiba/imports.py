"""海外からの輸入: 大手の牧場が毎年、海外の繁殖牝馬と種牡馬を少し輸入する。

輸入した馬は日本所属になる(country は空にし、生まれた国を origin に残す)。外国産馬に出走の制限はない。
"""
import random

MARES = 20              # 毎年輸入する繁殖牝馬
STALLIONS = (1, 2)      # 毎年輸入する種牡馬(最小, 最大)
COUNTRY_NAME = {'英': 'イギリス', '愛': 'アイルランド', '仏': 'フランス', '米': 'アメリカ', '豪': 'オーストラリア', '香': '香港',
                '加': 'カナダ', '亜': 'アルゼンチン', '伊': 'イタリア', '独': 'ドイツ', '新': 'ニュージーランド'}


def bring_in(w, h, owner_id):
    """輸入する: 日本所属にして、生まれた国を origin に残す。"""
    h.origin = h.country
    h.country = None
    w.ped[h.id] = w.ped[h.id][:5] + (None,)
    w.name_en.pop(h.id, None)
    if h.status == 'f_broodmare':
        h.status = 'broodmare'
    elif h.status == 'f_stallion':
        h.status = 'stallion'
        h.stud_fee = None   # 年末に日本での種付け料が決まる
    h.owner_id = owner_id
    h.trainer_id = None
    h.dirty = True


def year_end(w, y):
    """年末: 大手牧場が、海外の繁殖牝馬と種牡馬を少し輸入する。"""
    rng = random.Random((w.seed or 0) * 65537 + y)
    date = f'{y}-12-28'
    big = sorted(w.people_of('breeder'), key=lambda p: -p.scale)[:30]
    mares = [h for h in w.horses.values() if h.status == 'f_broodmare' and 4 <= y - h.birth_year <= 14]
    mares.sort(key=lambda h: -(h.earnings + 3000 * h.g1_wins + 800 * h.grade_wins + rng.random() * 2000))
    for h in mares[:MARES]:
        bring_in(w, h, rng.choices(big, weights=[p.scale for p in big])[0].id)
    # 種牡馬: 実績のある外国の種牡馬(8〜14歳)から
    sts = [h for h in w.horses.values() if h.status == 'f_stallion' and 8 <= y - h.birth_year <= 14]
    sts.sort(key=lambda h: -(h.earnings + 5000 * h.g1_wins + rng.random() * 3000))
    for h in sts[:rng.randint(*STALLIONS)]:
        bring_in(w, h, rng.choice(big).id)
        w.event(date, 'import', f'{w.name_of(h.id)}({COUNTRY_NAME.get(h.origin, h.origin)}産)が種牡馬として輸入された', h.id)


def origin_text(origin):
    return f'{COUNTRY_NAME.get(origin, origin)}産' if origin else ''
