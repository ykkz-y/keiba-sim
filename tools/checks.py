"""tools の各スクリプトに渡す、題材ごとの内容(題材ファイル)"""

# replay_check.py: 世界を作る指定、進め方の並び、質問への答え、比べない表
# 1年目の種付け(10週)と再種付け(15週)、年末、2年目の前半を、区切りごとに開き直して通る
OPTIONS = {}
STEPS = [('week', 1)] * 12 + [('month', 1), ('year', 1)] + [('week', 1)] * 12
SKIP_TABLES = ()

# check.py: 行の長さや字下げなど、直していない指摘は見逃す。1年の計算が重いので、simtest は1世界を1年だけ回す
LINT_IGNORE = 'E741,E501,E127,E128,E271,E272,E302,F841'
QUICK = (1, 1)


def answerer():
    """質問から答えを選ぶ関数を作る(このシミュレーターは尋ねない)"""
    return lambda q: q['options'][0][0]


# simtest.py・longtest.py: 1年の進め方と、比べる指標
YEAR = ('year', 1)
REAL = {'1人気勝率': .28, 'G1の1人気': .30, '18頭の割合': .30}     # 目安にする値(docs/DESIGN.md の6章)


def check(w):
    """1年終わるごとに、記録に食い違いがないかを確かめる"""
    q = w.con.execute
    year = w.year - 1
    assert q('SELECT COUNT(*) FROM race WHERE year=?', (year,)).fetchone()[0] > 3000, 'レースの数'
    assert not q('SELECT 1 FROM race c WHERE c.year=? AND c.field_size != '
                 '(SELECT COUNT(*) FROM result r WHERE r.race_id=c.id)', (year,)).fetchone(), '頭数と結果の数'
    assert not q('SELECT 1 FROM race c WHERE c.year=? AND NOT EXISTS '
                 '(SELECT 1 FROM result r WHERE r.race_id=c.id AND r.finish=1)', (year,)).fetchone(), '勝ち馬のないレース'
    assert q('SELECT COUNT(*) FROM award WHERE year=?', (year,)).fetchone()[0], '年度表彰がない'
    gone = [h for h in w.horses.values() if h.status in ('retired', 'dead')]
    assert not gone, 'メモリーに引退馬が残っている'


def measure(w):
    """直前の年の指標。列の名前は REAL とそろえる"""
    year = w.year - 1

    def value(sql):
        return w.con.execute(sql, (year,)).fetchone()[0] or 0.0

    fav = 'SELECT AVG(r.finish IS 1) FROM result r JOIN race c ON c.id=r.race_id WHERE c.year=? AND r.popularity=1'
    return {'1人気勝率': value(fav), 'G1の1人気': value(fav + " AND c.grade='G1'"),
            '18頭の割合': value('SELECT AVG(field_size=18) FROM race WHERE year=?'),
            '平均頭数': value('SELECT AVG(field_size) FROM race WHERE year=?')}
