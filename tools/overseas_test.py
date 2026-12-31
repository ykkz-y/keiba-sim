"""画面なしで長期間進め、海外主要レースで日本馬がどれくらい勝てるかを集計する。

使い方: python tools/overseas_test.py [年数] [シード]
save/base_<seed>.db(前史直後の世界)をコピーして使う。ラップ等の詳細計算は省く。
"""
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(encoding='utf-8')

from keiba import overseas, season, world  # noqa: E402
from keiba.model import World  # noqa: E402


def main():
    years = int(sys.argv[1]) if len(sys.argv) > 1 else 50
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    base = f'save/base_{seed}.db'
    path = f'save/ovs_{seed}.db'
    if not os.path.exists(base):
        w = world.new_world(base, seed, log=None)
        w.con.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        w.con.close()
    for ext in ('', '-wal', '-shm'):
        if os.path.exists(path + ext):
            os.remove(path + ext)
    shutil.copy(base, path)
    w = World.load(path)
    y0 = w.year
    t0 = time.time()
    for i in range(years):
        y = w.year
        while w.year == y:
            season.advance_week(w, detail=False)
        w.flush()
        w.con.commit()
        n = w.con.execute("SELECT COUNT(*) FROM result r JOIN race c ON c.id=r.race_id JOIN horse h ON h.id=r.horse_id "
                          "WHERE c.year=? AND h.country IS NULL AND c.venue IN (%s)" % ','.join(
                              f"'{v}'" for v in overseas.courses.OVERSEAS_VENUES), (y,)).fetchone()[0]
        print(f'{y}年 終了 ({time.time() - t0:.0f}秒) 日本馬の海外出走 延べ{n}', flush=True)
    report(w, y0, w.year - 1)


def report(w, y0, y1):
    con = w.con
    nyears = y1 - y0 + 1
    print(f'\n===== {y0}〜{y1}年({nyears}年)海外主要レースの日本馬 =====')
    print(f'{"レース":<22}{"出走年":>5}{"延べ":>5}{"勝利":>5}{"勝率":>7}{"年あたり勝つ確率":>10}  勝ち馬(年)')
    tot_s = tot_w = 0
    for r in overseas.races():
        rows = con.execute(
            "SELECT c.year, h.name, r.finish FROM result r JOIN race c ON c.id=r.race_id JOIN horse h ON h.id=r.horse_id "
            "WHERE c.name=? AND c.year BETWEEN ? AND ? AND h.country IS NULL", (r['name'], y0, y1)).fetchall()
        starts = len(rows)
        wins = [x for x in rows if x['finish'] == 1]
        yrs = len({x['year'] for x in rows})
        tot_s += starts
        tot_w += len(wins)
        rate = f'{len(wins) / starts * 100:5.1f}%' if starts else '    -'
        print(f"{overseas.SHORT.get(r['name'], r['name']):<22}{yrs:>5}{starts:>5}{len(wins):>5}{rate:>7}"
              f"{len(wins) / nyears * 100:>9.0f}%  " + ', '.join(f"{x['name']}({x['year']})" for x in wins[:4])
              + (' …' if len(wins) > 4 else ''))
    print(f'\n合計: 延べ{tot_s}頭出走 {tot_w}勝 (勝率{tot_w / max(1, tot_s) * 100:.1f}%) 年平均 出走{tot_s / nyears:.1f}頭・{tot_w / nyears:.1f}勝')


if __name__ == '__main__':
    main()
