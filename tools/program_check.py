"""1年分の番組表を組んで集計を表示する。

使い方: python tools/program_check.py [年]
"""
import collections
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(encoding='utf-8')

from keiba import courses, program  # noqa: E402


def main():
    year = int(sys.argv[1]) if len(sys.argv) > 1 else 2026
    races = program.build_year(year, random.Random(1))
    print(f'{year}年 全{len(races)}レース  開催日数 {len({(r["date"], r["venue"]) for r in races})}')
    for c in courses.VENUES:
        _ = courses.course  # 全コースが引けることは build_year で確認済み
    by = collections.Counter
    print('クラス別:', dict(by(r['grade'] or program.CLASSES[r['cls']][0] for r in races)))
    print('年齢別:', dict(by(r['age'] for r in races)))
    print('芝ダ:', dict(by(r['surface'] for r in races)))
    print('場別:', dict(by(r['venue'] for r in races)))
    print()
    print('■ G1')
    for r in races:
        if r['grade'] == 'G1':
            c = courses.course(r['venue'], r['surface'], r['distance'])
            print(f"  {r['date']}({r['day']}) {r['name']:<16} {c.label}  {r['prize']}万円  コーナー記録地点{c.corner_points()}")
    print()
    d = '2026-05-31' if year == 2026 else races[len(races) // 2]['date']
    print(f'■ {d} 東京の番組')
    for r in races:
        if r['date'] == d and r['venue'] == '東京':
            print(f"  {r['race_no']:>2}R {r['name']:<18} {r['grade']:<3}{r['surface']}{r['distance']}m "
                  f"{r['weight']}  1着{r['prize']}万円  最大{r['max_runners']}頭")


if __name__ == '__main__':
    main()
