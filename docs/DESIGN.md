# 設計

競馬シミュレーターの仕組みと、コードを直すときに知っておくことをまとめている。コードを変えたら、この文書も同じ変更の中で直す。

- 言語: Python 3.12 以上の**標準ライブラリだけ**。画面は素の HTML/CSS/JS(フレームワークなし)
- 起動: `python main.py` → `keiba.server.main()` が `127.0.0.1:8300`(Windows 以外は 28300)で待ち受け、ブラウザを開く

## 1. 概要

架空の競走馬の世界を**1週ずつ**進めて眺めるシミュレーター。日本の競馬の番組(重賞は実名、条件戦は自動生成で1日12R)に沿って全レースを計算し、全馬・全レースの結果を SQLite に残す。

- プレイヤーはいない。世界は自律して動き、見る側は時間を進めて記録をたどる
- レースの動画はなく、結果(着順・タイム・通過順・上がり・オッズ)だけ
- 馬・人物・牧場はすべて架空
- **死亡は扱わない**: 種牡馬は24歳、繁殖牝馬は23歳で一律に引退する

## 2. モジュールの地図(`keiba/`)

| ファイル | 役割 |
|---|---|
| `model.py` | `Horse`・`Person`・`World`。動いている馬だけメモリに持ち、引退馬は DB にだけある。`World.flush()` で書き出し |
| `db.py` | スキーマ(`SCHEMA`)、`connect`(マイグレーション・追加テーブル)、`create`、`get_meta`/`set_meta` |
| `world.py` | 新しい世界: 人物・祖先馬・ニックス表 → `prehistory.run_year` を30年 |
| `prehistory.py` | 前史のまとめ計算(レースを1つずつは回さない)。重賞の勝ち馬を `history_winner` に |
| `season.py` | **1週の進行の中心**。`prepare_week`(出走馬を決める)/ `finish_week`(レース・休養・故障・週末の処理)/ `year_end` |
| `race.py` | 1レースの計算(能力→タイム→着順・通過順・上がり)、`core_ability`、`aptitude` |
| `rotation.py` | 重賞級の馬の目標レース(`h.target = "年:週:レース名"`)とローテーション、海外遠征の判断 |
| `program.py` / `racedata.py` / `courses.py` | 番組表(重賞の一覧・交流重賞・条件戦の割り振り)、正式名・略称、コース |
| `genetics.py` | 形質(`TRAITS`)、育種価 `bv` と素質 `pot`、仔の育種価、近交係数、成長曲線、毛色 |
| `breeding.py` | 生産: 種付け料の更新、配合の相手選び、受胎、誕生、種牡馬入り・繁殖入り、引退(`cull_breeding_stock`) |
| `lifecycle.py` | 1歳馬の登録など |
| `local.py` | 地方競馬(地方移籍・交流重賞の地方所属馬) |
| `overseas.py` | 海外の世界(欧・米・豪・香の架空の馬)、海外レース、来日・遠征の補正 |
| `imports.py` | 大手牧場による繁殖牝馬・種牡馬の輸入、`COUNTRY_NAME` |
| `awards.py` | 年度表彰(年末) |
| `market.py` | セリ(セレクト・サマー・オータム・繁殖牝馬)と馬体の印象 |
| `mating.py` | 配合: 予約(`mating_plan`)、種付け・再種付け |
| `fanvote.py` | 宝塚記念・有馬記念のファン投票 |
| `hof.py` | 顕彰馬(自動選出・手動の追加/取り消し) |
| `api.py` / `browse.py` / `stats.py` | 画面用の読み出し(馬・レース・人物・検索・系統図・リーディングなど) |
| `server.py` | http.server。`/api/<ep>` の GET/POST と静的ファイル。`App` がセーブを開閉 |
| `names.py` / `names_en.py` | 馬名・人名・牧場名の生成(カタカナ部品、外国馬は英単語) |
| `web/` | `index.html`・`app.js`(SPA。`routes.push([正規表現, 関数])`)・`style.css` |

その他: `tools/*.py`(検証用のスクリプト)、`save/`(セーブ。git の対象外)。

## 3. 時間の進み方

- 1年 = 53週前後。`w.year`・`w.week`(0 = 開幕前)。通算週は `season.aw(year, week) = year*60 + week`(`ready_at` などに使う)
- `server.App.advance` が週単位でジョブを回す。1週 = `season.prepare_week(w)`→ `season.finish_week(w, pend)`
- `prepare_week`: 番組を用意し、出走できる馬(`ready_at <= now`)が各レースに申し込み、重賞は頭数をそろえ(`_fill_graded`)、定員オーバーは除外する
  - 除外の優先: 重賞は賞金順 → 格上挑戦から外れる → ファン投票の上位10頭は外れない
  - 条件戦は除外回数の多い馬を優先する
- `finish_week`: レース計算 → 結果の記録 → 休養(`ready_at`)・故障・調子 → 週末の処理
  - 週末の処理: セリ(`market.weekly`)、配合(`mating.weekly`)、ファン投票(`fanvote.weekly`)
- `year_end`: 引退(G1馬は好調なら現役を続ける)→ 地方移籍 → 海外の世代交代 → 輸入 → 種牡馬入り・繁殖入り → `cull_breeding_stock` → 年度表彰 → 顕彰馬の判定(`hof.year_end`)→ 繁殖牝馬の補充 → 種付け料の更新

### 1年の主な予定(週)

| 週 | 出来事 |
|---|---|
| 1 | 牧場が種牡馬を予約(`mating.book`) |
| 10 | 種付け |
| 15 | 不受胎の再種付け(この仔は遅生まれ。2歳のうち `LATE_ADJ=-0.5`) |
| 28・34・41・50 | セレクト(当歳・1歳)・サマー・オータム・繁殖牝馬セール |
| 36 | 未勝利戦の終わり(`MAIDEN_END_WEEK`) |
| 宝塚・有馬の5・4・2週前 | ファン投票の中間発表・最終結果 |
| 年末 | `year_end` |

## 4. データの持ち方

### 4.1 メモリと DB(重要)

- `World.horses` には**動いている馬**(現役・幼駒・種牡馬・繁殖牝馬・海外の現役/種牡馬/繁殖牝馬など)だけを持つ。引退馬は `flush` のたびにメモリから外れ、DB にだけ残る。引退馬が必要なら `Horse.from_row(con.execute('SELECT * FROM horse WHERE id=?'))` で読む
- `World.ped[id] = (sire_id, dam_id, name, sex, birth_year, country)` は全馬の血統の索引(引退馬も含む)。父や名前を変えたら `ped` も直す
- **`flush` の落とし穴**: DB に既にある馬は、`STATE` の列(クラス・成績・状態など)しか UPDATE されない
  - 血統(`sire_id`)・系統・`bv`/`pot`・名前を書き換えたときは、`h.tmp['in_db'] = False` にして行ごと INSERT OR REPLACE させる
- `h.dirty = True` を付けないと書かれない。人物は `p.dirty`

### 4.2 テーブル(`db.py` の SCHEMA と `connect` で作るもの)

| テーブル | 中身 |
|---|---|
| `horse` | 全馬。基本・成績・状態・`bv_*`/`pot_*`(形質ごと)・`line_id`(系統の祖の id)・`family_id`・`origin`(輸入馬の生産国)・`country`(海外所属) |
| `person` | 騎手・調教師・馬主・生産者。`scale`(規模)、`intl`(海外志向) |
| `race` / `result` | レースと出走馬ごとの結果(着順・タイム・通過順・上がり・オッズ・人気・賞金) |
| `history_winner` | 前史の重賞勝ち馬 |
| `family` / `nick` | 牝系 / 系統どうしの相性(`w.nicks[(父系, 母父系)]`) |
| `award` | 年度表彰 |
| `event` | ニュース(`w.event(date, kind, text, horse_id)`) |
| `meta` | 年・週・設定。`db.get_meta/set_meta` |
| `sale_lot` | セリの上場馬と結果 |
| `mating` / `mating_plan` | 種付けの記録 / 予定(`year, mare_id, round` が主キー) |
| `fan_vote` | ファン投票(`stage` 1・2 = 中間、3 = 最終) |
| `hall_of_fame` | 顕彰馬(`how` = auto/manual、`status` = in/removed) |
| `person_rank` | 人物の年ごとの成績 |

マイグレーションは `db.connect` で行う(列の追加は `_MIGRATE`、古いセーブの「死亡」は引退に直す、など)。新しい列・テーブルは必ずここで既存セーブにも足す。

### 4.3 馬の状態(`horse.status`)

`foal`(当歳・1歳)→ `racing`(JRA)/ `local`(地方)→ `retired` / `stallion` / `broodmare`。
海外の馬は `overseas` / `f_stallion` / `f_broodmare`(`country` あり)。`dead` は使わない(古いセーブは `connect` で直る)。

## 5. 能力と遺伝(`genetics.py`)

- 形質 `TRAITS`(平均50・標準偏差10前後の尺度)
  - 走る力(`RUNNING`): スピード・スタミナ・瞬発力・パワー・根性・先行力・賢さ
  - その他: 気性・健康・芝/ダート適性・重馬場・得意距離(m)・成長型(負=早熟)・馬体重
- `bv`(育種価、仔に伝わる)と `pot`(素質、その馬の上限)
  - 仔の `bv` = 両親の平均(平均回帰0.98)+ メンデルのばらつき + インブリードした祖先への引き寄せ
  - `pot` = `bv` + 環境のばらつき + ニックス − 近交による健康の低下
- 成長: `growth_factor(g, age)` は2歳夏0.82 → ピーク1.0 → 衰え。普通型は4.5歳がピーク
- 総合の強さの目安: `rating(pot, age, surface, dist)`
- 近交係数: `inbreeding_of_mating`(Wright、5代)。`breeding.MAX_F = 0.07` を超える配合は避ける

## 6. レースと競走生活

- `race.run`: 実力 = `core_ability + aptitude`(馬場・距離・回り・競馬場の相性)+ 調子 + 間隔 + 騎手・調教師 + 斤量 + 枠 + `NOISE=3.4`。そこに出遅れ・掛かり・不利・スタミナ切れ・ペースを加えてタイムにする
- 目安(現状の調整値)
  - 1番人気の勝率は全体で約28%、G1 で25〜35%
  - フルゲート(18頭立て)は3割前後
  - リーディング騎手は年200勝前後
- 主な調整の定数(`season.py`)
  - `REST_MULT=1.2`・`ENTRY_SKIP=0.12`: 出走の頻度
  - `JOCKEY_PICK=0.3`・`JOCKEY_REST=0.35`: 有力騎手の集まり方
  - `JRA_SHARE=0.70`: 2歳で JRA に登録される割合
  - `ODDS_TEMP`: オッズの付き方
- 番組(`program.py`): 条件戦の割り振り
  - `UPGRADE_2TO3=0.4`: 10R の2勝クラスを3勝クラスにする割合
  - `SAT_MAIN_OPEN=0.3`: 土曜メインをオープンにする割合
  - `UPGRADE_1TO2=0.25`: 12R の1勝クラスを2勝クラスにする割合
  - 3勝クラスは13頭前後、オープンは16頭前後(オープンの混雑はレース数では直らない)
- 重賞級は `rotation.plan` で目標レースに向けて使う(前哨戦は目標の5〜9週前)。G1 馬は G1・G2 だけを目標にする
- 海外遠征: 遠征好き(馬主と調教師の `intl`)× `ABROAD_RATE=0.5`。1レースに日本馬は4頭まで。目安は日本産の馬で年40〜60戦・海外G1 年4〜6勝
  - **統計を取るときは `origin IS NULL` で日本産に絞る**。輸入された外国馬は `country` が空になるので、日本馬に混ざる
- 年末の引退: 年齢・成績・健康で確率。G1 馬は最近の着順が平均4着以内なら引退しにくく、その年に G1 を勝った5歳以下は確率を半分にする

## 7. 生産(`breeding.py`・`mating.py`)

- 種付け料: 年1回 `update_stud_fees`。自身と産駒の成績で順位を付け、35万〜3000万円にする
- 配合: 牝馬の格に釣り合う種牡馬の中から、`種付け料^2.5 × 格の近さ` の重みで選ぶ(`plan_matings`)
  - 枠は `book_caps`(40 + 160 × 順位^1.5、最大約200頭)。人気の種牡馬は満口になる
- 受胎率: 最初の種付け0.62、再種付け0.53(1年で約0.82)。15歳を超えると1歳ごとに−0.03
- 種牡馬入り・繁殖入り: 枠の空きと成績で決める
- 引退: 種牡馬 `STALLION_RETIRE_AGE=24`、繁殖牝馬 `MARE_RETIRE_AGE=22`(23歳で引退)。不振な種牡馬・余った繁殖牝馬も引退する

## 8. 世界の作り方(`world.py`・`prehistory.py`)

- 祖先の種牡馬30頭(それぞれが系統の祖)と、牝系100(祖先の牝馬とその娘)から始める
- 前史30年はまとめ計算(`prehistory.run_year`)。レースは1つずつ回さない
- 前史の重賞: G1 馬は G1 中心(G3 に出ず、G2 は半分見送る)、`PH_G1_GO=0.85`、得意距離から600m(`PH_DIST_BAND`)を超えるレース・苦手な馬場には出ない、2歳 G1 は1つまで
- 顕彰馬は、セーブを開いたときに1回だけまとめて判定する(`hof.ensure`、meta `hof_init`)

## 9. 画面と API

- 画面は `web/app.js` の `routes`(ハッシュの正規表現と関数の組)で切り替える
  - 進行・全体: `#/`、`#/saves`、`#/new`、`#/settings`
  - 日程・レース: `#/calendar`、`#/day/<date>`、`#/race/<id>`、`#/race/<id>/card`
  - 重賞: `#/graded`、`#/graded/<name>`、`#/fanvote/<year>`
  - 記録: `#/leading`、`#/awards`、`#/records`、`#/hof`
  - 系統図: `#/sirelines`、`#/sireline/<id>`、`#/families`、`#/family/<id>`
  - 馬・人物: `#/horse/<id>`、`#/person/<id>`、`#/search/<q>`、`#/find`
  - セリ: `#/market`、`#/sale/<year>/<key>`
- 今いる画面のメニューは `markNav()` が光らせる。下の階層は `NAV_PARENT` で親の項目に寄せる
- API は `server.py` の `_api_get`・`_api_post`。時間を進める処理は別スレッドで1週ずつ行い、DB へのアクセスはロックで1週単位に区切る
- ほかのサイトのページから操作されないよう、`Handler._allowed` で `Host` と `Origin` を確かめ、POST は `Content-Type: application/json` だけを受け付ける(それ以外は 403)
- 起動時はセーブを開かない。画面で選んだときに `App.open` が開く

## 10. 直すときの約束事

- 標準ライブラリだけで動かす
- 実在の人物・競走馬の名前を使わない(`names.py` の `REAL_PEOPLE`・`FAMOUS`)
- 検証は実際に回して数字で確かめる(世界を作る → 数年回す → `tools/` で指標を見る)

### よくある落とし穴

- `flush` の UPDATE は `STATE` の列だけ(4.1)。血統・能力を変えたら `tmp['in_db']=False`
- 引退馬はメモリにいない。`w.horses.get(id)` が None なら DB から読む
- 輸入馬は `country` が空、`origin` に生産国が入る。日本馬だけの統計では `origin IS NULL` で絞る
- `prepare_week` より前は `w.program` が空(世界を作った直後の週0)。海外の世界は1週目に作られる(`overseas.ensure_world`)
- 週の番号は年をまたぐと戻る。「○週まで回す」ときは年も見る
- `db.connect` のマイグレーションは、テーブルがまだないとき(新しいセーブ)にも通るように書く
