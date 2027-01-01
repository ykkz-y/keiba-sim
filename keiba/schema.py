"""表の定義(題材ファイル)。meta 表は db.py が作る"""
import json

from . import codec
from .genetics import TRAITS

# 版の読み替えでも作り直すので、この2つの表の定義は分けておく
HORSE_TABLE = """CREATE TABLE IF NOT EXISTS horse (
    id INTEGER PRIMARY KEY,
    name TEXT,                -- 未登録の当歳・1歳は NULL(表示は「母名の生年」)
    sex TEXT NOT NULL,        -- 牡 牝 騸
    birth_year INTEGER NOT NULL,
    color TEXT,
    color_gene TEXT,
    sire_id INTEGER,
    dam_id INTEGER,
    family_id INTEGER,
    line_id INTEGER,          -- 父系をたどった祖先(サイアーラインの祖)
    breeder_id INTEGER,
    owner_id INTEGER,
    trainer_id INTEGER,
    status TEXT NOT NULL,     -- foal / racing / retired / stallion / broodmare(死亡は扱わない)
    debut_date TEXT,
    retire_date TEXT,
    retire_reason TEXT,
    death_year INTEGER,
    inbreed_f REAL,
    nick REAL,
    ability BLOB,             -- 育種価 bv と素質 pot(codec.py)
    hand REAL,                -- 正=右回り得意
    venue_aff BLOB,           -- 競馬場ごとの補正(codec.py)
    style TEXT,               -- 脚質
    -- 競走成績(集計値。明細は result)
    cls TEXT,                 -- 現在のクラス newcomer/maiden/1win/2win/3win/open
    starts INTEGER DEFAULT 0,
    wins INTEGER DEFAULT 0,
    seconds INTEGER DEFAULT 0,
    thirds INTEGER DEFAULT 0,
    earnings INTEGER DEFAULT 0,   -- 獲得賞金(万円)
    grade_wins INTEGER DEFAULT 0,
    g1_wins INTEGER DEFAULT 0,
    prehistory INTEGER DEFAULT 0, -- 1=前史の馬(レース明細なし)
    stud_fee INTEGER,             -- 種付け料(万円)
    value INTEGER,                -- 評価額(万円)
    -- 現役中の状態
    ready_at INTEGER,             -- 出走可能になる通算週(年*60+週)
    condition REAL,               -- 調子 -1〜+1
    cur_weight INTEGER,           -- 現在の馬体重
    last_race TEXT,               -- 前走日
    last_jockey INTEGER,
    injury TEXT,                  -- 休養中の故障名
    -- 世間の評価(走破タイムから作る指数の加重平均)。芝・ダート別
    rating_turf REAL, rating_dirt REAL,
    runs_turf INTEGER DEFAULT 0, runs_dirt INTEGER DEFAULT 0,
    form TEXT,                    -- 直近5走の着順(新しい順、カンマ区切り。中止は18)
    target_dist REAL,             -- 厩舎が見立てるこの馬の距離
    target TEXT,                  -- 目標レース '年:週:レース名'
    country TEXT,                 -- 外国馬の所属国(英 愛 仏 米 豪 香)。日本の馬は NULL
    name_en TEXT,                 -- 外国馬の英字名
    origin TEXT,                  -- 輸入した馬の生まれた国(日本所属の外国産馬)
    late INTEGER,                 -- 1=遅生まれ(再種付けで受胎した仔。2歳のうちは少し不利)
    -- 開き直しても同じ結果にするための、メモリーの状態(model.py)
    seq INTEGER,                  -- World.horses に並んでいる順
    memo TEXT                     -- Horse.tmp のうち週をまたぐもの(JSON)
);"""

RESULT_TABLE = """CREATE TABLE IF NOT EXISTS result (
    race_id INTEGER,
    horse_id INTEGER,
    frame INTEGER, number INTEGER,
    impost REAL,              -- 斤量
    jockey_id INTEGER, trainer_id INTEGER, owner_id INTEGER,
    body_weight INTEGER, weight_diff INTEGER,
    odds REAL, popularity INTEGER,
    finish INTEGER,           -- 着順(取消・除外・中止は NULL)
    status TEXT,              -- '' / 取消 / 除外 / 中止 / 降着
    time REAL,                -- 走破タイム(秒)
    margin TEXT,              -- 着差
    corners TEXT,             -- コーナー通過順 例 '3-3-2-1'
    last3f REAL,              -- 上り3F
    prize INTEGER,            -- 獲得賞金(万円)
    cond REAL,                -- レース時点の調子(-1〜+1)
    PRIMARY KEY (race_id, horse_id)
) WITHOUT ROWID;"""

SCHEMA = f"""
-- 人物: 騎手 jockey / 調教師 trainer / 馬主 owner / 生産者 breeder
CREATE TABLE IF NOT EXISTS person (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    sex TEXT,
    birth_year INTEGER,
    region TEXT,              -- 美浦/栗東、牧場の所在地など
    prefix TEXT,              -- 馬主の冠名
    skill REAL,               -- 騎乗・調教・相馬眼など
    scale INTEGER,            -- 馬主の規模、牧場の繁殖牝馬数の目安、厩舎の馬房数
    money INTEGER,            -- 所持金(万円)
    active INTEGER DEFAULT 1,
    from_year INTEGER,        -- デビュー・開業年
    to_year INTEGER,          -- 引退年
    intl REAL,                -- 海外志向度 0〜1(馬主・調教師)
    name_en TEXT              -- 外国人の英字名
);

-- 牝系(家系)。root_mare_id がその家系の祖。分岐した家系は parent_id を持つ。
CREATE TABLE IF NOT EXISTS family (
    id INTEGER PRIMARY KEY,
    root_mare_id INTEGER,
    parent_id INTEGER,
    name TEXT
);

{HORSE_TABLE}
CREATE INDEX IF NOT EXISTS ix_horse_sire ON horse(sire_id);
CREATE INDEX IF NOT EXISTS ix_horse_dam ON horse(dam_id);
CREATE INDEX IF NOT EXISTS ix_horse_status ON horse(status);

-- 系統間の相性(ニックス)。line_a=父の系統、line_b=母父の系統。内部値。
CREATE TABLE IF NOT EXISTS nick (
    line_a INTEGER,
    line_b INTEGER,
    value REAL,
    PRIMARY KEY (line_a, line_b)
);

-- 種付けの記録
CREATE TABLE IF NOT EXISTS mating (
    year INTEGER,
    mare_id INTEGER,
    stallion_id INTEGER,
    foal_id INTEGER,          -- 不受胎・流産は NULL
    result TEXT,              -- 受胎/不受胎/流産/死産
    round INTEGER             -- 1=最初の種付け、2=不受胎のあとの再種付け
);
CREATE INDEX IF NOT EXISTS ix_mating_mare ON mating(mare_id);
CREATE INDEX IF NOT EXISTS ix_mating_stallion ON mating(stallion_id, year);

CREATE TABLE IF NOT EXISTS race (
    id INTEGER PRIMARY KEY,
    year INTEGER, week INTEGER, date TEXT, day TEXT,
    venue TEXT, race_no INTEGER,
    name TEXT, grade TEXT, cls TEXT,
    surface TEXT, distance INTEGER, course TEXT,
    age TEXT, sex TEXT, weight_rule TEXT,
    prize INTEGER,            -- 1着本賞金(万円)
    going TEXT,               -- 良/稍重/重/不良
    weather TEXT,
    field_size INTEGER,
    laps TEXT,                -- 200mごとのラップ(秒) をカンマ区切り
    pace TEXT                 -- H/M/S
);
CREATE INDEX IF NOT EXISTS ix_race_date ON race(date);
CREATE INDEX IF NOT EXISTS ix_race_name ON race(name);

{RESULT_TABLE}
CREATE INDEX IF NOT EXISTS ix_result_horse ON result(horse_id);
CREATE INDEX IF NOT EXISTS ix_result_jockey ON result(jockey_id);

-- 前史(詳細レースなし)の主要競走の勝ち馬
CREATE TABLE IF NOT EXISTS history_winner (
    year INTEGER, race_name TEXT, grade TEXT, horse_id INTEGER
);

-- 年度表彰
CREATE TABLE IF NOT EXISTS award (
    year INTEGER, category TEXT, horse_id INTEGER, score REAL
);
CREATE INDEX IF NOT EXISTS ix_award_year ON award(year);

-- 出来事(ニュース): 引退、種牡馬入り、故障、記録など
CREATE TABLE IF NOT EXISTS event (
    id INTEGER PRIMARY KEY,
    date TEXT, kind TEXT, text TEXT,
    horse_id INTEGER, person_id INTEGER
);
CREATE INDEX IF NOT EXISTS ix_event_date ON event(date);

-- メモリーにいる馬の、丸める前の bv・pot。horse の列は小数3桁なので、開き直しはこちらを使う
CREATE TABLE IF NOT EXISTS horse_exact (id INTEGER PRIMARY KEY, v BLOB);

-- 使用中の馬名。en=1 は英字名。重なりを避けるための一覧(model.py)
CREATE TABLE IF NOT EXISTS used_name (en INTEGER, name TEXT, PRIMARY KEY (en, name)) WITHOUT ROWID;

-- 顕彰馬。how: auto/manual、status: in/removed(外した馬は自動で選び直さない)
CREATE TABLE IF NOT EXISTS hall_of_fame (horse_id INTEGER PRIMARY KEY, year INTEGER, how TEXT, status TEXT,
    reasons TEXT, date TEXT);

-- お気に入りの馬(favorite.py)
CREATE TABLE IF NOT EXISTS favorite (horse_id INTEGER PRIMARY KEY);

-- ファン投票(宝塚記念・有馬記念)。stage: 1・2=中間発表、3=最終結果
CREATE TABLE IF NOT EXISTS fan_vote (year INTEGER, race TEXT, stage INTEGER, rank INTEGER, horse_id INTEGER,
    votes INTEGER);

-- 配合の予定。round=1 は最初の種付け、2 は再種付け
CREATE TABLE IF NOT EXISTS mating_plan (year INTEGER, mare_id INTEGER, stallion_id INTEGER, round INTEGER,
    PRIMARY KEY (year, mare_id, round));

-- セリの上場馬と結果
CREATE TABLE IF NOT EXISTS sale_lot (id INTEGER PRIMARY KEY, year INTEGER, sale TEXT, session TEXT, lot INTEGER,
    horse_id INTEGER, seller_id INTEGER, est INTEGER, price INTEGER, buyer_id INTEGER, status TEXT);
CREATE INDEX IF NOT EXISTS ix_sale_lot_horse ON sale_lot(horse_id);
CREATE INDEX IF NOT EXISTS ix_sale_lot_sale ON sale_lot(year, sale);

-- 終わった年のリーディング順位(人物ページで1回計算して残す)
CREATE TABLE IF NOT EXISTS person_rank (kind TEXT, year INTEGER, person_id INTEGER, rank INTEGER,
    PRIMARY KEY (kind, year, person_id));
"""


def _rebuild(con, name, sql, exprs):
    """表を新しい定義で作り直し、中身を移す。索引は、残すものだけ作り直す"""
    con.execute(sql.replace(f'CREATE TABLE IF NOT EXISTS {name} (', f'CREATE TABLE new_{name} (', 1).rstrip(';'))
    cols = [r[1] for r in con.execute(f'PRAGMA table_info(new_{name})')]
    con.execute(f'INSERT INTO new_{name}({",".join(cols)}) SELECT {",".join(exprs.get(c, c) for c in cols)} '
                f'FROM {name}')
    con.execute(f'DROP TABLE {name}')
    con.execute(f'ALTER TABLE new_{name} RENAME TO {name}')
    for line in SCHEMA.splitlines():
        if line.startswith('CREATE INDEX') and f' ON {name}(' in line:
            con.execute(line)


def _pack(con):
    """版2→3: 能力と競馬場の相性を詰め、result の主キーの索引と、あまり使わない索引をなくす"""
    names = [f'{p}_{k}' for p in ('bv', 'pot') for k in TRAITS]
    n = len(TRAITS)

    def ability(*v):
        return codec.pack_ability(dict(zip(TRAITS, v[:n])), dict(zip(TRAITS, v[n:])))

    def affinity(text):
        return codec.pack_affinity(json.loads(text)) if text else None

    con.create_function('pack_ability', len(names), ability, deterministic=True)
    con.create_function('pack_affinity', 1, affinity, deterministic=True)
    _rebuild(con, 'horse', HORSE_TABLE,
             {'ability': f'pack_ability({",".join(names)})', 'venue_aff': 'pack_affinity(venue_aff)'})
    _rebuild(con, 'result', RESULT_TABLE, {})
    con.execute('DROP INDEX IF EXISTS ix_result_trainer')
    con.execute('DROP INDEX IF EXISTS ix_result_owner')


# 版 n のセーブを n+1 にする手順。{n: ['ALTER TABLE ...']} か {n: 接続を受け取る関数}
MIGRATE = {
    1: ['CREATE TABLE favorite (horse_id INTEGER PRIMARY KEY)'],
    2: _pack,
}
