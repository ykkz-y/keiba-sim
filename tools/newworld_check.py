"""架空世界を新規作成し(前史を回し)、血統まわりの集計を表示する。

使い方: python tools/newworld_check.py [シード] [前史年数]
"""
import collections
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(encoding='utf-8')

from keiba import codec, genetics, world  # noqa: E402


def pedigree_lines(w, hid, gen=5):
    """5代血統表をテキストで。"""
    out = []

    def rec(h, depth, prefix):
        if depth > gen or not h:
            return
        out.append(f'{"  " * depth}{prefix}{w.name_of(h)}')
        s, d = w.parents(h)
        rec(s, depth + 1, '父 ')
        rec(d, depth + 1, '母 ')
    rec(hid, 0, '')
    return out


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    years = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    os.makedirs('save', exist_ok=True)
    path = f'save/check_{seed}.db'
    for ext in ('', '-wal', '-shm'):
        if os.path.exists(path + ext):
            os.remove(path + ext)
    w = world.new_world(path, seed, prehistory_years=years)
    con = w.con
    print()
    print('■ 頭数', dict(con.execute('SELECT status, COUNT(*) FROM horse GROUP BY status').fetchall()))
    print('■ 出生数(年別)', [r[1] for r in con.execute('SELECT birth_year, COUNT(*) FROM horse GROUP BY birth_year ORDER BY 1')][-12:])
    print('■ 名前の重複', con.execute('SELECT COUNT(*) FROM (SELECT name FROM horse WHERE name IS NOT NULL GROUP BY name HAVING COUNT(*)>1)').fetchone()[0])

    print('\n■ 種付け料上位の種牡馬')
    for r in con.execute("SELECT id, name, birth_year, stud_fee, g1_wins, earnings, line_id FROM horse "
                         "WHERE status='stallion' ORDER BY stud_fee DESC LIMIT 10"):
        n = con.execute('SELECT COUNT(*), SUM(grade_wins) FROM horse WHERE sire_id=?', (r['id'],)).fetchone()
        print(f"  {r['name']:<10} {r['birth_year']}年生 {r['stud_fee']:>5}万円  G1{r['g1_wins']}勝 "
              f"産駒{n[0]}頭 重賞{n[1] or 0}勝  {w.name_of(r['line_id'])}系")

    print('\n■ 現役種牡馬の父系(サイアーラインの祖ごと)')
    c = collections.Counter(w.name_of(r[0]) for r in con.execute("SELECT line_id FROM horse WHERE status='stallion'"))
    print('  ', c.most_common())
    alive_lines = len({r[0] for r in con.execute("SELECT line_id FROM horse WHERE status IN ('stallion','racing','foal')")})
    print(f'   祖30頭のうち、現役・当歳に父系が残っているのは {alive_lines} 系統')

    print('\n■ 牝系(家系)ごとの現役繁殖牝馬数 上位')
    for r in con.execute("SELECT f.name, COUNT(*) n FROM horse h JOIN family f ON h.family_id=f.id "
                         "WHERE h.status='broodmare' GROUP BY f.id ORDER BY n DESC LIMIT 8"):
        print(f'   {r[0]}系 {r[1]}頭')
    nf = con.execute("SELECT COUNT(DISTINCT family_id) FROM horse WHERE status='broodmare'").fetchone()[0]
    print(f'   100家系のうち繁殖牝馬が残っているのは {nf} 家系')

    print('\n■ 近交係数(直近世代)')
    fs = [r[0] for r in con.execute('SELECT inbreed_f FROM horse WHERE birth_year=?', (w.year - 1,))]
    print(f'   平均 {sum(fs) / len(fs) * 100:.2f}%  3.125%以上(3×3相当) {sum(f >= 0.031 for f in fs) / len(fs) * 100:.1f}%')

    print('\n■ 能力の推移(世代ごとの素質の平均: スピード / スタミナ)')
    gens = collections.defaultdict(list)
    for year, blob in con.execute('SELECT birth_year, ability FROM horse WHERE birth_year % 5 = 0'):
        gens[year].append(codec.unpack_ability(blob)[1])
    for year, pots in sorted(gens.items()):
        speed, stamina = (sum(p[k] for p in pots) / len(pots) for k in ('speed', 'stamina'))
        print(f'   {year}年生  {speed:.1f} / {stamina:.1f}  ({len(pots)}頭)')

    print('\n■ 前史の日本ダービー・有馬記念の勝ち馬(直近5年)')
    for r in con.execute("SELECT year, race_name, horse_id FROM history_winner WHERE race_name IN ('日本ダービー','有馬記念') "
                         'ORDER BY year DESC, race_name LIMIT 10'):
        print(f'   {r[0]} {r[1]:<8} {w.name_of(r[2])}  (父 {w.name_of(w.parents(r[2])[0])})')

    top = con.execute("SELECT horse_id FROM history_winner WHERE race_name='日本ダービー' ORDER BY year DESC LIMIT 1").fetchone()
    if top:
        print(f'\n■ {w.name_of(top[0])} の5代血統表')
        for line in pedigree_lines(w, top[0]):
            print('  ' + line)
        s, d = w.parents(top[0])
        F, cr = genetics.inbreeding_of_mating(s, d, w.parents)
        for a, (g1, g2, _f) in cr.items():
            gs = g1 + g2
            print(f'   クロス: {w.name_of(a)} {"・".join(map(str, g1))}×{"・".join(map(str, g2))} '
                  f'({genetics.blood_quantum(gs):.2f}%)')
    print(f'\nDB サイズ {os.path.getsize(path) / 1e6:.1f}MB')


if __name__ == '__main__':
    main()
