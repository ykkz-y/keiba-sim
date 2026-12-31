"""能力と遺伝。

各馬は形質ごとに「育種価(bv: 仔に伝わる値)」と「素質(pot: その馬自身の上限能力)」を持つ。
- 仔の育種価 = 両親の育種価の平均 + メンデルのばらつき + インブリードした祖先への引き寄せ
- 素質 = 育種価 + 環境のばらつき + ニックス(系統の相性)
  インブリードは体質(健康)を弱め、ばらつきを大きくする。
能力の尺度はおおむね平均50・標準偏差10。
"""
import math

# 遺伝する形質: キー → (表示名, 集団平均, 育種価の標準偏差, 環境の標準偏差)
TRAITS = {
    'speed': ('スピード', 50, 7, 6),
    'stamina': ('スタミナ', 50, 7, 6),
    'sharp': ('瞬発力', 50, 7, 6),
    'power': ('パワー', 50, 7, 6),
    'guts': ('根性', 50, 7, 6),
    'start': ('先行力', 50, 7, 6),
    'wisdom': ('賢さ', 50, 7, 6),
    'temper': ('気性', 50, 7, 7),       # 高いほど落ち着いている
    'health': ('健康', 50, 6, 8),       # 高いほど故障しにくい
    'turf': ('芝適性', 50, 8, 6),
    'dirt': ('ダート適性', 50, 8, 6),
    'heavy': ('重馬場', 50, 6, 8),
    'dist': ('得意距離', 1800, 300, 200),  # m
    'growth': ('成長型', 0.0, 0.45, 0.35),  # 負=早熟 正=晩成
    'body': ('馬体重', 470, 16, 12),       # kg(牝馬は -12)
}
RUNNING = ('speed', 'stamina', 'sharp', 'power', 'guts', 'start', 'wisdom')

INBREED_PULL = 3.0      # インブリードした祖先の育種価へ寄せる強さ(×2F)
INBREED_HEALTH = 150.0  # 健康の低下(×F)
REGRESSION = 0.98       # 育種価の平均回帰(長期の能力インフレ抑制)
NICK_TRAITS = RUNNING[:5]


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def growth_type(g):
    if g < -0.45:
        return '早熟'
    if g > 0.45:
        return '晩成'
    return '普通'


def peak_age(g):
    """能力が最大になる年齢(年)。早熟≈3.5歳、普通≈4.5歳、晩成≈5.5歳。"""
    return 4.5 + clamp(g, -1.5, 1.5) * 1.1


def growth_factor(g, age):
    """age(小数の年齢)での素質に対する発揮率。2歳夏で0.82前後、ピークで1.0、その後ゆるやかに衰える。"""
    pk = peak_age(g)
    start = 1.75
    if age <= pk:
        t = clamp((age - start) / (pk - start), 0.0, 1.0)
        return 0.80 + 0.20 * (1 - (1 - t) ** 2)
    over = age - pk - 0.7
    if over <= 0:
        return 1.0
    return max(0.6, 1.0 - 0.035 * over - 0.02 * over * over)


# ---- 毛色 ---------------------------------------------------------------
# 遺伝子: E(黒色色素) A(アグーチ) G(芦毛, 優性) を2文字ずつ。例 'EeAagg'

def random_color_gene(rng):
    e = ''.join('E' if rng.random() < 0.55 else 'e' for _ in range(2))
    a = ''.join('A' if rng.random() < 0.6 else 'a' for _ in range(2))
    g = ''.join('G' if rng.random() < 0.04 else 'g' for _ in range(2))
    return _norm(e) + _norm(a) + _norm(g)


def _norm(p):
    return ''.join(sorted(p))  # 大文字が先


def inherit_color_gene(rng, s, d):
    out = ''
    for i in (0, 2, 4):
        out += _norm(rng.choice(s[i:i + 2]) + rng.choice(d[i:i + 2]))
    return out


def color_name(gene, rng):
    if 'G' in gene[4:6]:
        return '芦毛'
    if gene[0:2] == 'ee':
        return '栃栗毛' if rng.random() < 0.15 else '栗毛'
    if 'A' in gene[2:4]:
        return '黒鹿毛' if rng.random() < 0.3 else '鹿毛'
    return '青毛' if rng.random() < 0.3 else '青鹿毛'


# ---- 能力の生成 ------------------------------------------------------------

def founder_bv(rng, quality=0.0):
    """祖先馬の育種価。quality は走る形質の平均への上乗せ(標準偏差単位)。"""
    bv = {}
    for k, (_n, mean, sd, _e) in TRAITS.items():
        q = quality if k in RUNNING else 0.0
        bv[k] = rng.gauss(mean + q * sd, sd)
    # 短距離型はスタミナが低め、長距離型はスタミナが高め
    bv['stamina'] += (bv['dist'] - 1800) / 260 * 3
    bv['speed'] -= (bv['dist'] - 1800) / 260 * 1.5
    return bv


DRIFT_BACK = 0.25       # 世代全体の平均のずれを毎年この割合だけ戻す


def child_bv(rng, sire_bv, dam_bv, inbreeding, drift=None):
    """仔の育種価。inbreeding は [(祖先の育種価dict, その祖先によるF)] と全体F。

    drift は直近の世代平均の、基準値からのずれ。全員を同じだけ戻すので、親子間の差は保たれる。
    """
    crosses, F = inbreeding
    bv = {}
    for k, (_n, mean, sd, _e) in TRAITS.items():
        mid = (sire_bv[k] + dam_bv[k]) / 2
        mid = mean + REGRESSION * (mid - mean)
        if drift:
            mid -= DRIFT_BACK * drift.get(k, 0.0)
        pull = sum(2 * f * INBREED_PULL / 3 * (abv[k] - mid) for abv, f in crosses)
        bv[k] = mid + pull + rng.gauss(0, sd / math.sqrt(2) * (1 + 4 * F))
    return bv


def potential(rng, bv, sex, F=0.0, nick=0.0):
    """素質(その馬自身の能力上限)。"""
    pot = {}
    for k, (_n, mean, _sd, env) in TRAITS.items():
        v = bv[k] + rng.gauss(0, env * (1 + 2 * F))
        if k in NICK_TRAITS:
            v += nick
        pot[k] = v
    pot['health'] -= INBREED_HEALTH * F
    if sex == '牝':
        pot['body'] -= 12
    pot['dist'] = clamp(pot['dist'], 1000, 3600)
    for k in TRAITS:
        if k not in ('dist', 'growth', 'body'):
            pot[k] = clamp(pot[k], 1, 120)
    return pot


def birth_extras(rng):
    """遺伝しない個性: 左右回りの得意不得意、競馬場ごとの相性。"""
    hand = rng.gauss(0, 3)                      # 正=右回りが得意
    aff = {}
    from .courses import VENUES
    for v in VENUES:
        if rng.random() < 0.25:
            aff[v] = round(rng.gauss(0, 3), 1)
    return round(hand, 1), aff


def rating(pot, age=None, surface='芝', dist=2000):
    """総合的な強さの目安(前史や評価用)。age を与えると成長段階を反映する。"""
    w_sta = 0.08 + 0.22 * clamp((dist - 1000) / 2600, 0, 1)
    base = (0.30 * pot['speed'] + w_sta * pot['stamina'] + 0.15 * pot['sharp'] + 0.10 * pot['power']
            + 0.08 * pot['guts'] + 0.05 * pot['start'] + 0.05 * pot['wisdom'])
    base /= (0.73 + w_sta)
    apt = pot['turf'] if surface == '芝' else pot['dirt']
    base += (apt - 50) * 0.15
    base -= ((dist - pot['dist']) / 400) ** 2 * 1.5
    if age is not None:
        base *= growth_factor(pot['growth'], age)
    return base


# ---- インブリード -----------------------------------------------------------

def ancestor_paths(horse_id, parents, max_gen):
    """{祖先id: [経路, ...]}。経路は horse_id から祖先の手前までの馬idのタプル(horse_id を含む)。"""
    out = {}
    frontier = [(horse_id, (horse_id,))]
    for _g in range(max_gen):
        nxt = []
        for h, path in frontier:
            for p in parents(h):
                if p:
                    out.setdefault(p, []).append(path)
                    nxt.append((p, path + (p,)))
        frontier = nxt
    return out


def inbreeding_of_mating(sire_id, dam_id, parents, max_gen=5):
    """交配から生まれる仔の近交係数F(Wrightの式、仔から5代まで)とクロス情報。

    戻り値: (F, {祖先id: (父側の世代リスト, 母側の世代リスト, Fへの寄与)})
    世代は仔から数える(父=1)。「3×4」の表記はこの世代リストをそのまま使う。
    """
    sp = ancestor_paths(sire_id, parents, max_gen - 1)
    dp = ancestor_paths(dam_id, parents, max_gen - 1)
    sp.setdefault(sire_id, []).append(())
    dp.setdefault(dam_id, []).append(())
    F = 0.0
    crosses = {}
    for a in set(sp) & set(dp):
        f = 0.0
        for p1 in sp[a]:
            s1 = set(p1)
            for p2 in dp[a]:
                if s1.isdisjoint(p2):
                    f += 0.5 ** (len(p1) + len(p2) + 1)
        if f > 0:
            F += f
            crosses[a] = (sorted(len(p) + 1 for p in sp[a]), sorted(len(p) + 1 for p in dp[a]), f)
    return F, crosses


def blood_quantum(gens):
    """「奇跡の血量」式の血量(%)。gens は仔から数えた世代のリスト。"""
    return sum(100 * 0.5 ** g for g in gens)
