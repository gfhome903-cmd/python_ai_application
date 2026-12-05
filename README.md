# ✍️ AI ライティングツール

Python + Streamlit + Gemini API で作った、個人用のオールインワン AI ライティングツールです。
データベースやログインは使わず、履歴はローカルの `data/history.json` に保存されます。

## 機能

| ツール | 内容 |
|---|---|
| 📝 ブログ記事作成 | テーマ・キーワード・読者・トーン・文字数から見出し付き記事を執筆 |
| ✉️ メール返信 | 受信メールを貼るだけで、関係性やトーンに合った返信を複数案作成 |
| 📋 文章の要約 | 3行要約・箇条書き・TL;DR・議事録形式などで要約 |
| ✅ 校正・推敲 | 誤字脱字の修正から大幅な改善まで。修正点の一覧表つき |
| 🔄 リライト・トーン変換 | ビジネス向け・やさしく・簡潔に などへ書き換え |
| 📏 文字数調整 | 文章を膨らませる／指定文字数まで短くする |
| 🌐 翻訳 | 意訳・直訳・ビジネス向けなどスタイルを選んで翻訳 |
| 💡 タイトル・キャッチコピー | 記事タイトル・メール件名・広告コピーなどの案出し |
| 📣 SNS投稿作成 | X / Instagram / Threads / LinkedIn などに合わせた投稿文 |
| 🧠 構成案・アイデア出し | 記事・プレゼン・動画台本の構成やブレスト |
| 💬 フリーチャット | 文章に関する何でも相談 |

共通機能
- 回答のストリーミング表示
- 生成後に「もっと短く」などの**追加指示で何度でも修正**
- 文字数表示・Markdown ダウンロード・コピー用表示
- 履歴の保存／呼び出し／削除（サイドバー）
- モデル・temperature の切り替え（モデルは無料枠で使えるものだけを表示）

## セットアップ

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env
```

`.env` を開き、[Google AI Studio](https://aistudio.google.com/apikey) で取得した API キーを `GEMINI_API_KEY=` に書きます
（`.env` を作らずに、画面のサイドバーで入力しても使えます）。

## 起動

```powershell
.venv\Scripts\streamlit run app.py
```

ブラウザで http://localhost:8501 が開きます。

## ファイル構成

```
app.py              画面（Streamlit）
writer/tools.py     各ツールの入力項目とプロンプト ← ツール追加はここに Tool を足すだけ
writer/llm.py       Gemini API 呼び出し（ストリーミング）
writer/history.py   履歴の JSON 保存
data/history.json   履歴（自動作成）
```
