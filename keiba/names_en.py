"""外国馬・外国人の名前(英字とカタカナ読み)。

外国馬は英単語1〜3語で名付ける(実際の規則どおり、空白込み18文字まで)。
カタカナ表記は読みを空白なしでつなげたもの。
"""

# 国名の略号(アルファベット表示のとき)
COUNTRY_CODE = {'英': 'GB', '愛': 'IRE', '仏': 'FR', '米': 'USA', '豪': 'AUS', '香': 'HK'}

# 名前の前に来やすい語(形容詞・色・称号など)
_HEAD = """
Admiral:アドミラル Amber:アンバー Ancient:エンシェント Arctic:アークティック Autumn:オータム Bold:ボールド
Brave:ブレイヴ Bright:ブライト Broad:ブロード Burning:バーニング Calm:カーム Captain:キャプテン
Celtic:ケルティック Clever:クレバー Cosmic:コズミック Crimson:クリムゾン Crystal:クリスタル Dancing:ダンシング
Dark:ダーク Deep:ディープ Distant:ディスタント Double:ダブル Duke:デューク Eastern:イースタン Emerald:エメラルド
Endless:エンドレス Eternal:エターナル Fair:フェア Far:ファー Fast:ファスト Fierce:フィアース Fine:ファイン
Flying:フライング Free:フリー Frosty:フロスティ Gentle:ジェントル Gilded:ギルデッド Glorious:グロリアス
Grand:グランド Great:グレート Green:グリーン Grey:グレイ Hidden:ヒドゥン High:ハイ Highland:ハイランド
Honest:オネスト Iron:アイアン Ivory:アイボリー Jolly:ジョリー Lady:レディ Last:ラスト Little:リトル
Lone:ローン Lord:ロード Lucky:ラッキー Magic:マジック Major:メジャー Master:マスター Merry:メリー
Midnight:ミッドナイト Mighty:マイティ Misty:ミスティ Modern:モダン Morning:モーニング Mystic:ミスティック
Noble:ノーブル Northern:ノーザン Ocean:オーシャン Old:オールド Pale:ペイル Perfect:パーフェクト Prairie:プレーリー
Proud:プラウド Quick:クイック Quiet:クワイエット Rapid:ラピッド Rare:レア Red:レッド Restless:レストレス
Rich:リッチ Roaring:ローリング Rocky:ロッキー Royal:ロイヤル Rustic:ラスティック Sacred:セイクリッド
Scarlet:スカーレット Secret:シークレット Silent:サイレント Silver:シルバー Sir:サー Smart:スマート
Southern:サザン Spring:スプリング Steady:ステディ Storm:ストーム Strong:ストロング Summer:サマー Sunny:サニー
Swift:スウィフト Tall:トール True:トゥルー Twilight:トワイライト Velvet:ベルベット Western:ウエスタン
Wild:ワイルド Winter:ウインター Wise:ワイズ Young:ヤング Golden:ゴールデン Blue:ブルー Black:ブラック
White:ホワイト Lunar:ルナー Solar:ソーラー Urban:アーバン Valiant:ヴァリアント
""".split()

# 名前の後ろに来やすい語(名詞)
_TAIL = """
Abbey:アビー Anchor:アンカー Angel:エンジェル Archer:アーチャー Arrow:アロー Ballad:バラッド Banner:バナー
Baron:バロン Bay:ベイ Beacon:ビーコン Bell:ベル Blaze:ブレイズ Bloom:ブルーム Breeze:ブリーズ Bridge:ブリッジ
Brook:ブルック Canyon:キャニオン Castle:キャッスル Charm:チャーム Chief:チーフ Comet:コメット Crown:クラウン
Dancer:ダンサー Dawn:ドーン Desert:デザート Diamond:ダイヤモンド Dream:ドリーム Eagle:イーグル Echo:エコー
Empire:エンパイア Falcon:ファルコン Fable:フェイブル Field:フィールド Flame:フレイム Flight:フライト
Forest:フォレスト Fortune:フォーチュン Fountain:ファウンテン Fox:フォックス Galaxy:ギャラクシー Garden:ガーデン
Gate:ゲート Glory:グローリー Guardian:ガーディアン Harbour:ハーバー Harp:ハープ Hawk:ホーク Heart:ハート
Heir:エア Hero:ヒーロー Hill:ヒル Horizon:ホライズン Hunter:ハンター Island:アイランド Jewel:ジュエル
Journey:ジャーニー Keeper:キーパー Kingdom:キングダム Knight:ナイト Lagoon:ラグーン Lake:レイク Lancer:ランサー
Legend:レジェンド Light:ライト Lion:ライオン Mariner:マリナー Meadow:メドウ Melody:メロディ Mirage:ミラージュ
Monarch:モナーク Moon:ムーン Mountain:マウンテン Night:ナイト Oak:オーク Oasis:オアシス Odyssey:オデッセイ
Palace:パレス Pearl:パール Pilot:パイロット Pioneer:パイオニア Pirate:パイレーツ Poet:ポエット Prince:プリンス
Princess:プリンセス Prophet:プロフェット Quest:クエスト Rain:レイン Ranger:レンジャー Raven:レイヴン
Rebel:レベル Rhythm:リズム Ridge:リッジ River:リバー Road:ロード Rose:ローズ Runner:ランナー Saga:サーガ
Sailor:セイラー Savanna:サバンナ Scholar:スカラー Shadow:シャドウ Shore:ショア Sky:スカイ Sonnet:ソネット
Spark:スパーク Spirit:スピリット Star:スター Stream:ストリーム Summit:サミット Sun:サン Symphony:シンフォニー
Tempest:テンペスト Thunder:サンダー Tide:タイド Tiger:タイガー Tower:タワー Trail:トレイル Treasure:トレジャー
Valley:ヴァレー Venture:ベンチャー Voyage:ヴォヤージュ Warrior:ウォリアー Wave:ウェーブ Wind:ウインド
Wing:ウイング Wonder:ワンダー Breaker:ブレイカー Chaser:チェイサー Rider:ライダー Spear:スピア Sword:ソード
""".split()


def _pairs(words):
    out = []
    for x in words:
        en, kana = x.split(':')
        out.append((en, kana))
    return out


HEAD = _pairs(_HEAD)
TAIL = _pairs(_TAIL)

# 実在の有名馬と同じ名前は作らない
FAMOUS_EN = {
    'Golden Horn', 'Sea Bird', 'Dancing Brave', 'Royal Academy', 'Storm Cat', 'Northern Dancer', 'Black Caviar',
    'Golden Sixty', 'Silent Witness', 'Night Shift', 'Royal Applause', 'Star Appeal', 'Dream Well', 'High Chaparral',
    'Grand Lodge', 'Lucky Sovereign', 'Silver Charm', 'Free House', 'Western Dancer', 'Rich Tapestry',
    'Admiral Rous', 'Sir Ivor', 'Mill Reef', 'Brigadier Gerard', 'Swift Rose', 'Bold Ruler', 'Bold Venture',
    'Midnight Sun', 'Silver Wind', 'Deep Impact', 'Red Rum', 'Noble Dancer', 'Desert King', 'Desert Orchid',
    'Golden Fleece', 'Northern Light', 'Morning Star', 'Wild Risk', 'True Knight',
}


def make_horse_name(rng, used_kana, used_en):
    """(カタカナ, 英字) を返す。"""
    for _ in range(500):
        r = rng.random()
        if r < 0.12:
            parts = [rng.choice(TAIL)]
        elif r < 0.85:
            parts = [rng.choice(HEAD), rng.choice(TAIL)]
        elif r < 0.93:
            parts = [rng.choice(TAIL), rng.choice(TAIL)]
        else:
            parts = [rng.choice(HEAD), rng.choice(HEAD), rng.choice(TAIL)]
        if len({p[0] for p in parts}) < len(parts):
            continue
        en = ' '.join(p[0] for p in parts)
        kana = ''.join(p[1] for p in parts)
        if len(en) > 18 or en in FAMOUS_EN or en in used_en or kana in used_kana:
            continue
        used_en.add(en)
        used_kana.add(kana)
        return kana, en
    while True:   # 最後の手段: 2語 + 数を増やした組み合わせ
        parts = [rng.choice(HEAD), rng.choice(TAIL), rng.choice(TAIL)]
        en = ' '.join(p[0] for p in parts)
        kana = ''.join(p[1] for p in parts)
        if en not in used_en and kana not in used_kana:
            used_en.add(en)
            used_kana.add(kana)
            return kana, en


# 外国人の名前。苗字は実在の騎手・調教師と重ならないよう、あまり多くない英語圏の姓から選ぶ
_FIRST = """
John:ジョン William:ウィリアム James:ジェームズ Thomas:トーマス Oliver:オリバー Ryan:ライアン Jack:ジャック
Luca:ルカ Pierre:ピエール Michael:マイケル Daniel:ダニエル Hugh:ヒュー Blake:ブレイク Samuel:サミュエル
Henry:ヘンリー Patrick:パトリック Liam:リアム Connor:コナー Nathan:ネイサン Lucas:ルーカス Marc:マルク
Antoine:アントワーヌ Julien:ジュリアン Tyler:タイラー Brandon:ブランドン Ethan:イーサン Mason:メイソン
Callum:カラム Declan:デクラン Owen:オーウェン Felix:フェリックス Adrian:エイドリアン
""".split()
_LAST = """
Ashcombe:アッシュコム Bramwell:ブラムウェル Carrow:キャロウ Dunleavy:ダンリービー Elsworth:エルズワース
Fairleigh:フェアリー Galbraith:ガルブレイス Hollister:ホリスター Ingleby:イングルビー Kilbride:キルブライド
Larkworth:ラークワース Merriman:メリマン Netherby:ネザービー Ormsby:オームズビー Pennington:ペニントン
Quenby:クェンビー Radwell:ラドウェル Stanmore:スタンモア Thornbury:ソーンベリー Upwood:アップウッド
Vantley:ヴァントリー Whitcombe:ウィットコム Yardley:ヤードリー Ashdown:アッシュダウン Brackley:ブラックリー
Calderwood:コールダーウッド Delacroix:ドラクロワ Fontenay:フォントネー Garnier:ガルニエ Lavalle:ラヴァル
Marchand:マルシャン Rochefort:ロシュフォール Kinsella:キンセラ Mulcahy:マルケイ Tallon:タロン
Brennock:ブレノック Holloway:ホロウェイ Waverley:ウェイバリー Linfield:リンフィールド Kestrel:ケストレル
""".split()
FIRST = _pairs(_FIRST)
LAST = _pairs(_LAST)


def make_person_name(rng):
    """(カタカナ, 英字) を返す。"""
    f, s = rng.choice(FIRST), rng.choice(LAST)
    return f'{f[1]}・{s[1]}', f'{f[0]} {s[0]}'
