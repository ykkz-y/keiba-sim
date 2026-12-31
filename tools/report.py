"""画面なしでゲームを数年進め、年ごとの詳しい統計(人気別の成績、脚質、G1の結果)を表示する。

使い方: python tools/report.py [年数] [シード]
前史を回した直後の世界を save/base_<seed>.db として保存し、2回目以降はそれをコピーして使う
(作り直すときは base_<seed>.db を消す)。
"""
import collections
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(encoding='utf-8')

from keiba import season, world  # noqa: E402
from keiba.model import World  # noqa: E402


def fmt_time(t):
    m, s = divmod(t, 60)
    return f'{int(m)}:{s:04.1f}' if m else f'{s:.1f}'


def report_year(w, y, t):
    con = w.con
    n_race, avg_field = con.execute('SELECT COUNT(*), AVG(field_size) FROM race WHERE year=?', (y,)).fetchone()
    print(f'\n===== {y}年  ({t:.0f}秒)  {n_race}レース  平均{avg_field:.1f}頭立て =====')
    rows = con.execute('SELECT r.popularity, r.finish, r.odds FROM result r JOIN race c ON r.race_id=c.id '
                       'WHERE c.year=? AND r.popularity<=3', (y,)).fetchall()
    for p in (1, 2, 3):
        sub = [x for x in rows if x[0] == p]
        win = sum(1 for x in sub if x[1] == 1) / len(sub)
        top3 = sum(1 for x in sub if x[1] and x[1] <= 3) / len(sub)
        print(f'  {p}番人気  勝率{win * 100:4.1f}%  複勝率{top3 * 100:4.1f}%  平均オッズ{sum(x[2] for x in sub) / len(sub):.1f}')
    big = con.execute('SELECT COUNT(*) FROM result r JOIN race c ON r.race_id=c.id WHERE c.year=? AND r.finish=1 '
                      'AND r.odds>=50', (y,)).fetchone()[0]
    print(f'  単勝50倍以上の勝利 {big}回')
    st = collections.Counter()
    for (corners,) in con.execute('SELECT r.corners FROM result r JOIN race c ON r.race_id=c.id WHERE c.year=? '
                                  'AND r.finish=1 AND r.corners<>""', (y,)):
        first = int(corners.split('-')[-1])
        st['4角1番手' if first == 1 else '4角2-4番手' if first <= 4 else '4角5番手以下'] += 1
    print('  勝ち馬の4角位置', dict(st))
    print('  クラス別頭数', dict(collections.Counter(h.cls for h in w.live('racing'))))
    starts = con.execute('SELECT COUNT(*) FROM result r JOIN race c ON r.race_id=c.id WHERE c.year=?', (y,)).fetchone()[0]
    print(f'  現役{len(w.live("racing"))}頭  延べ出走{starts}  繁殖牝馬{len(w.live("broodmare"))}  '
          f'種牡馬{len(w.live("stallion"))}')
    print('  引退理由', dict(con.execute('SELECT retire_reason, COUNT(*) FROM horse WHERE retire_date LIKE ? '
                                    'GROUP BY retire_reason', (f'{y}-%',)).fetchall()))
    print('  ■ G1')
    for c in con.execute("SELECT * FROM race WHERE year=? AND grade='G1' ORDER BY date", (y,)):
        r = con.execute('SELECT r.*, h.name FROM result r JOIN horse h ON h.id=r.horse_id '
                        'WHERE race_id=? AND finish=1', (c['id'],)).fetchone()
        print(f"   {c['name']:<14}{c['surface']}{c['distance']} {c['going']:<2} {r['name']:<10} "
              f"{fmt_time(r['time']):>7} 上り{r['last3f']} {r['popularity']}人気 {r['corners']:<11} "
              f"ペース{c['pace']} ラップ{c['laps']}")


def main():
    years = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    os.makedirs('save', exist_ok=True)
    base = f'save/base_{seed}.db'
    path = f'save/sim_{seed}.db'
    if not os.path.exists(base):
        w = world.new_world(base, seed, log=None)
        w.con.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        w.con.close()
    for ext in ('', '-wal', '-shm'):
        if os.path.exists(path + ext):
            os.remove(path + ext)
    shutil.copy(base, path)
    w = World.load(path)
    for _ in range(years):
        y = w.year
        t0 = time.time()
        while w.year == y:
            season.advance_week(w)
        w.flush()
        w.con.commit()
        report_year(w, y, time.time() - t0)
    print(f'\nDB {os.path.getsize(path) / 1e6:.0f}MB')


if __name__ == '__main__':
    main()
