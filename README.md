# ガチャポチ（gacha.netaful.jp）

バンダイ（ガシャポン）とタカラトミーアーツ（ガチャ）の公式の発売スケジュールを、
**発売週・税込価格・全◯種・JANコード／品番**で記録する静的サイト。GitHub Pages で配信し、読者の表示時に公式へは問い合わせない。

- 出どころ（2社だけ。ほかのメーカーは入れない）
  - バンダイ: ガシャポンオフィシャルサイト「発売スケジュール」 https://gashapon.jp/schedule/?ym=YYYYMM（静的HTML。robots.txt は無い）
  - タカラトミーアーツ: 「ガチャ発売カレンダー」 https://www.takaratomy-arts.co.jp/items/gacha/calendar/?ym=YYYYMM（静的HTML。robots.txt は全許可）
- 記録するのは事実だけ（シリーズ名・メーカー・税込価格・発売週の公式表記・全◯種・対象年齢・区分・JAN／品番・公式リンク）。
  公式の説明文と画像は保存も表示もしない。非公式である旨をフッターと about に出す。

## 構成

| パス | 役割 |
|---|---|
| `scripts/crawl.py` | 日次の巡回と `data/items/<ID>.json` の更新。発売週の変更・外れ・延期の記録、歯止めつき |
| `scripts/bandai_parse.py` / `tta_parse.py` | 一覧・詳細（・タカラトミーアーツのおしらせ）のパーサー |
| `scripts/weeks.py` | 2社の発売週の表記を月曜始まりの週にそろえる換算 |
| `scripts/generate_site.py` | `data/` から `docs/` 一式を生成 |
| `scripts/make_icons.py` | カプセルのドット絵アイコン（価格帯で色分け）を `static/icons/capsule/` に作る |
| `scripts/backfill.py` | 過去分の一括取得（初期データ用。生HTMLはリポジトリの外へ） |
| `scripts/fetch.py` / `fileio.py` / `htmltext.py` | HTTP取得（正直なUA・ブロック時は停止・間隔と上限）／一時ファイル経由の書き込み／HTMLの平文化 |
| `scripts/notify.py` | ntfy で新作の要約・失敗を通知（`NTFY_TOPIC` 未設定なら何もしない） |
| `config.json` | サイト名・URL・GA4/AdSense（空なら出さない）・メーカー情報・価格帯・巡回設定・関連サイト |
| `.github/workflows/update.yml` | 取得→テスト→生成→コミット＆push→通知（Cloud Scheduler から workflow_dispatch） |
| `.github/workflows/test.yml` | PR・main push で単体テストと生成確認 |

### ページ

| URL | 中身 |
|---|---|
| `/` | 今週発売・来週発売（月曜始まりの週）、新着（公式スケジュールに新しく載ったもの、7日以内）、発売週がまだ決まっていないもの |
| `/week/`・`/week/YYYY-MM-DD/` | 発売週別（その週の月曜の日付）。2社を並べ、公式の表記も併記。前後の週へのリンク。一覧はトップと同じカード（スマホ幅でも横スクロールなしで価格・種類数が見える） |
| `/archive/`・`/archive/YYYY-MM/` | 公式スケジュールの月別。週ごとの見出し＋週未定・週の記載なし |
| `/maker/`・`/maker/<bandai\|tta>/`・`/maker/<maker>/YYYY-MM/` | メーカー別（月ごと） |
| `/price/`・`/price/<帯>/` | 1回の税込価格の帯（200円以下／300円／400円／500円／501円以上）。価格未取得は振り分けない。1ページ最大500件 |
| `/items/<ID>/` | 1シリーズ＝1ページ。ID はバンダイ `bandai-<JAN13桁>`、タカラトミーアーツ `tta-<品番>` |
| `/search/` | `search-index.json` をブラウザで絞り込む検索（名前・JAN・品番、メーカー・価格帯で絞り込み） |
| `/about/` | 出典・非公式である旨・発売週のそろえ方・延期の扱い |
| `/feed.json` | ポチフル連携（feed 仕様 v1、`source: gacha`、公式スケジュールに載った日が3日以内・最大20件。初期取り込み分は入れない） |
| `/sitemap.xml`・`/robots.txt` | 姉妹サイトと同じ形（AI学習ボットは Disallow） |

RSS は付けない（ポチ共通の決定。RSS は電書・家電・林檎だけ）。

### データ（`data/items/<ID>.json`）

`id`・`maker`・`code`（JAN13桁 or 品番）・`jan`・`name`・`link`・`price`（税込、未取得は null）・`category`（バンダイの区分）・
`types`／`types_count`（全◯種）・`age`（バンダイの対象年齢）・`detail_on`（詳細を取った日）・`detail_release_text`・`detail_fail`・
`schedule`（公式スケジュールへの掲載。月ごとに `ym`・`label`（公式表記）・`week`（換算した週の月曜）・`tbd`・`resale`（再入荷）・
`first_seen`・`last_seen`・`gone_since`）・`notices`（延期のお知らせ）・`first_seen`・`initial`（初期取り込み）・`history`。

表示に使う「発売時期」は、外れていない・再入荷でない掲載のうち最も早い月（`crawl.primary_entry`）。

## 発売週のそろえ方（`scripts/weeks.py`）

- タカラトミーアーツ「12月21日週発売」: 表記の日付の週（実データでは月曜）。公式の注記は「出荷予定日の3日目以降の週で表記」。月曜でなければその週の月曜に寄せて警告。
- バンダイ「12月第3週より順次」: 公式の定義は**未確認**。「その月の1日を含む週（日曜始まりのカレンダーの行）を第1週」とみなし、その行の月曜から始まる週に寄せる。
  根拠は実データの並び（1日が水曜の月に第5週がある／1日が日曜の4か月はどれも第5週が無く、第1週に25〜44件）。日曜始まり→月曜始まりで1日ずれる。
- 「未定」と月だけの先出し（タカラトミーアーツ「1月発売予定」）は週なし（`tbd`）。見出しの無い古い形式（タカラトミーアーツの2025年6月以前）は週なし。

## 日次の巡回と歯止め

当月・翌月（20日以降は翌々月も）の一覧を2社分（4〜6リクエスト）、タカラトミーアーツのおしらせ欄（1リクエスト）、
一覧に載っていて詳細をまだ取っていないシリーズの詳細（1回の上限80、発売の近い順）。間隔7秒、1回の上限90リクエスト。
401・403・429・チャレンジ画面は即停止（回避しない）。詳細1件の取得失敗では止めず、翌日に取り直す（3回失敗で諦める）。

一覧の変化:
- 同じ月の中で見出しが変わった（「未定」→週つき、第2週→第3週など）→ 履歴「発売週の変更」。
- その日に取った月の一覧から消えた → その月の掲載に `gone_since`、履歴「公式スケジュールから外れた」。別の月に載り直せば掲載が増える（延期は2行で残る）。
- バンダイの「再入荷」は、その月の掲載の `resale`。
- タカラトミーアーツの「発売日延期のお知らせ」は、題名の「」内とシリーズ名が一致したら `notices` に付ける（自動で週は動かさない）。

| 歯止め | しきい値（`config.json` の `crawl`） | 当たったら |
|---|---|---|
| 当月の一覧が読めない・別の月が返る・0件 | — | データを変えずに失敗 |
| 翌月以降が0件に（記録済みがあるのに） | — | 同上（未公開の月は飛ばすだけ） |
| ある月の件数の急減 | 記録済み `month_drop_min` 20件以上で `month_drop_ratio` 0.5 未満 | 同上 |
| 1か月の件数が多すぎる | `max_month_items` 400 | 同上 |
| 見出し・名前・（バンダイの）価格が読めない割合 | その月が `parse_fail_min_items` 10件以上で `max_parse_fail_ratio` 0.3 超 | 同上 |
| 詳細を読めない割合 | `detail_fail_min` 10件以上で 0.3 超 | 同上 |

## パーサーの対応範囲

- バンダイ一覧: `pg-tit__week` の見出し（「◯月第◯週より順次」「未定」）、カードの `jan_code`（16桁＝JAN13桁＋000）・名前・価格（カンマ付き可）・区分（data-category）・再入荷の印。ページの年月（`pg-tit__main--mo`）で別の月が返ったことを検出。
- バンダイ詳細: `dt/dd` の発売時期・価格(税込)・種類数・対象年齢、og:title。
- タカラトミーアーツ一覧: `year_month` の年月、`group` ごとの h3（「◯月◯日週発売」「◯月発売予定」、見出し無しの古い形式）、`item.html?n=<品番>` と名前。一覧の後ろの検索欄・注記以降のリンクは拾わない。
- タカラトミーアーツ詳細: 「■価格:300円(税込)」（「税込」が無ければ採らない）・「■発売時期:…」・本文の「全◯種」（書式が揃っていないので最初の1つ）・アンケートリンクの13桁（チェックデジットが合うときだけ JAN として採る）。
- 取りこぼし・未対応は実装報告（マルの作業フォルダの `gacha-pochi-impl-report.md`）を参照。

## 手元での確認

**Python 3.12 以上**が必要（GitHub Actions も 3.12）。`scripts/generate_site.py` は f文字列の式の中でバックスラッシュを使っており、3.11 以前では構文エラーになる。標準ライブラリだけで動く。

```sh
python3 -m unittest discover -s tests          # テスト（ネットワークなし）
python3 scripts/generate_site.py               # docs/ を生成
python3 -m http.server 8000 -d docs            # http://localhost:8000/ で表示
python3 scripts/crawl.py --offline RAW_DIR     # 保存した生HTML（backfill.py と同じ並び）で日次巡回を試す（ネットワークなし）
```

## 運用で後から入れる値

- `config.json` の `ga_measurement_id`・`adsense_client_id`・`adsense_ad_slot`（空の間はタグも開示文も出ない。GA4だけ入れると「Googleアナリティクス（Cookie）を利用しています。」、両方で広告あり版の統一文）。
- ロゴ・favicon・OGP は `docs/assets/` に `logo.png`・`favicon.png`・`apple-touch-icon.png`・`ogp.jpg` を置く（2026-12-24 作成。アイコンは #7CB518、サイトの文字と線は読みやすさのため濃いめの #4A770E）。
- GitHub Secrets の `NTFY_TOPIC`（通知。未設定なら通知しない）。
