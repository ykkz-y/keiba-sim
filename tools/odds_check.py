"""オッズの付き方と頭数を測る。使い方: python tools/odds_check.py TEMP FLOOR SKIP REST [週数]"""
import os
import shutil
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(encoding='utf-8')

from keiba import courses, season  # noqa: E402
from keiba.model import World  # noqa: E402

temp, floor, skip, restm = float(sys.argv[1]), float(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4])
weeks = int(sys.argv[5]) if len(sys.argv) > 5 else 26
season.ODDS_TEMP, season.ODDS_FLOOR, season.ENTRY_SKIP, season.REST_MULT = temp, floor, skip, restm
if os.environ.get('JRA_SHARE'):
    season.JRA_SHARE = float(os.environ['JRA_SHARE'])
path = f"save/odds_{temp}_{floor}_{skip}_{restm}_{os.environ.get('JRA_SHARE', '')}.db"
for ext in ('', '-wal', '-shm'):
    if os.path.exists(path + ext):
        os.remove(path + ext)
shutil.copy(os.environ.get('BASE', 'save/base_1.db'), path)
w = World.load(path)
y = w.year
for _ in range(weeks):
    season.advance_week(w, detail=False)
    if w.week == 0:
        c = w.con
        yy = w.year - 1
        jra_ = '(' + ','.join(f"'{v}'" for v in courses.VENUES) + ')'
        ss = [r[0] for r in c.execute(f'SELECT field_size FROM race WHERE year=? AND venue IN {jra_}', (yy,))]
        print(f'  {yy}: 平均頭数 {sum(ss) / len(ss):.1f} 18頭 {sum(1 for x in ss if x == 18) / len(ss) * 100:.0f}% '
              f'現役 {len(w.live("racing"))}', flush=True)
c = w.con
jra = '(' + ','.join(f"'{v}'" for v in courses.VENUES) + ')'
od = {p: c.execute('SELECT AVG(odds), MAX(odds) FROM result r JOIN race x ON x.id=r.race_id '
                   f'WHERE x.field_size=18 AND r.popularity=? AND x.venue IN {jra}', (p,)).fetchone() for p in (1, 2, 5, 10, 15, 18)}
fav = c.execute(f'SELECT AVG(r.finish=1) FROM result r JOIN race x ON x.id=r.race_id WHERE r.popularity=1 AND x.venue IN {jra}').fetchone()[0]
sizes = [r[0] for r in c.execute(f'SELECT field_size FROM race WHERE venue IN {jra}')]
cnt = Counter(sizes)
mai = [r[0] for r in c.execute(f"SELECT field_size FROM race WHERE venue IN {jra} AND cls='maiden'")]
n_prog = sum(1 for r in w.program if r['week'] <= weeks and r['venue'] in courses.VENUES)
print(f'T={temp} F={floor} S={skip} R={restm}: 1人気 {od[1][0]:.1f}倍 2人気 {od[2][0]:.1f} 5人気 {od[5][0]:.1f} 10人気 {od[10][0]:.1f} '
      f'15人気 {od[15][0]:.1f} 18人気 {od[18][0]:.1f}(最大{od[18][1]:.0f}) | 1人気勝率 {fav * 100:.1f}% | '
      f'平均頭数 {sum(sizes) / len(sizes):.1f} 18頭 {cnt[18] / len(sizes) * 100:.0f}% 12頭以下 '
      f'{sum(v for k, v in cnt.items() if k <= 12) / len(sizes) * 100:.0f}% 未勝利平均 {sum(mai) / len(mai):.1f} | '
      f'不成立 {n_prog - len(sizes)} | 出走 {sum(sizes)}', flush=True)
w.con.close()
for ext in ('', '-wal', '-shm'):
    if os.path.exists(path + ext):
        os.remove(path + ext)
