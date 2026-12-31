"""騎手リーディングの分布を見る。使い方: python tools/jockey_check.py PICK REST [年数]"""
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(encoding='utf-8')

from keiba import season  # noqa: E402
from keiba.model import World  # noqa: E402

pick, rest = float(sys.argv[1]), float(sys.argv[2])
years = int(sys.argv[3]) if len(sys.argv) > 3 else 1
season.JOCKEY_PICK, season.JOCKEY_REST = pick, rest
if os.environ.get('TRAINER_CAP'):
    from keiba import lifecycle  # noqa: E402
    lifecycle.TRAINER_CAP = int(os.environ['TRAINER_CAP'])
path = f'save/jk_{pick}_{rest}_{os.environ.get("TRAINER_CAP", "")}.db'
for ext in ('', '-wal', '-shm'):
    if os.path.exists(path + ext):
        os.remove(path + ext)
shutil.copy(os.environ.get('BASE', 'save/base_1.db'), path)
w = World.load(path)
for _ in range(years):
    y = w.year
    while w.year == y:
        season.advance_week(w, detail=False)
    rows = w.con.execute("SELECT r.jockey_id, COUNT(*) n, SUM(r.finish=1) wn, SUM(r.finish=1 AND r.popularity=1) fav "
                         "FROM result r JOIN race c ON c.id=r.race_id WHERE c.year=? AND c.venue IN "
                         "('札幌','函館','福島','新潟','東京','中山','中京','京都','阪神','小倉') "
                         "GROUP BY 1 ORDER BY wn DESC LIMIT 10", (y,)).fetchall()
    fav = w.con.execute("SELECT AVG(r.finish=1) FROM result r JOIN race c ON c.id=r.race_id WHERE c.year=? "
                        "AND r.popularity=1", (y,)).fetchone()[0]
    print(f'PICK={pick} REST={rest} {y}: 上位騎手 騎乗/勝利 ' + ' '.join(f"{r['n']}/{r['wn']}" for r in rows)
          + f' | 1番人気勝率 {fav * 100:.1f}%', flush=True)
w.con.close()
for ext in ('', '-wal', '-shm'):
    if os.path.exists(path + ext):
        os.remove(path + ext)
