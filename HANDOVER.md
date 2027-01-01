# 引継ぎ

次に作業する Claude に向けた文書。仕組みは `docs/DESIGN.md`、使い方は `README.md` にある。

## いまの状態

土台は `../sim-template` の形になっている。次の作業は決まっていない。

## 決まっていること

- 眺めるだけ。馬主や馬券などの操作は足さない
- ポートは 8300(Windows 以外は 28300)
- 標準ライブラリだけで動かす
- ブラウザ版は GitHub Pages で公開している(https://ykkz-y.github.io/keiba-sim/)。`main` に送るたびに `.github/workflows/pages.yml` が組み立てて置き直す

## ブラウザ版の測定

Windows のヘッドレス Chrome(デスクトップ機)で測った値。シード 1。

| 項目 | 値 |
|---|---|
| 世界作成 | 約48秒 |
| 最初の1週 | 約14秒(海外の世界などをここで作る) |
| 1年進める | 約50〜65秒 |
| セーブの大きさ | 作成直後 55MB、1年後 78MB、約10年後 226MB |
| 約10年後の1週(保存まで) | 約2秒 |
| 約10年後の読み込み直し | 約3秒 |

時間は許せる範囲だが、セーブが1年で約17〜23MB増え続ける。スマートフォンの実機と Firefox・Safari は確かめていない。

## 直すときに確かめること

- `python tools/replay_check.py`: 途中で開き直しても同じ結果になること(数分)
- 進行の中身を変えないつもりの直しでは、同じシードの世界を直す前と後で数年進め、全表を比べる
- 共通ファイルの不具合を直したら `../sim-template` にも反映し、`python tools/common_diff.py` で確かめる
- `World.flush` の UPDATE は一部の列だけを書く(`docs/DESIGN.md` の 4.1)

## 分かっていて直していないこと

- 開幕前に「年末まで」「N年」を押すと、1週多く進む(`keiba/subject.py` の `weeks_of`)
- `python -m flake8 .` は、題材のファイル(`courses.py`・`season.py` など)の行の長さや字下げで指摘が出る(`tools/check.py` では、`checks.py` の `LINT_IGNORE` で見逃している。直したら指定を外す)
