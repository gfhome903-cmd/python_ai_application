# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 言語のルール

- ユーザーへの返答、説明、計画、作業の報告はすべて**日本語**で書くこと。
- このファイルを含むドキュメント（README.md など）、コード内のコメントや docstring、UI の文言、プロンプトも日本語で書くこと。
- 識別子（変数名・関数名・クラス名）、コマンド、ライブラリ名、API のパラメーター名は英語のままでよい。

## 概要

ブログ記事・メール返信・要約・校正・翻訳・SNS 投稿などをひとつにまとめた、個人用の AI ライティングツール。**Python + Streamlit + Gemini API**（`google-genai` SDK）で作っている。利用者は本人だけでローカル専用。データベースも認証もなく、履歴は JSON ファイルに保存する。

## 開発の方針

- 技術スタックは Python・Streamlit・Gemini API に固定する。ほかの LLM（OpenAI、Claude など）や Web フレームワークへの置き換えは、ユーザーが求めたときだけ行う。
- 個人用なので、データベース・ログイン認証・ユーザー管理は追加しない。保存が必要なデータは `data/` 配下のローカルファイル（JSON）にする。
- 依存ライブラリはできるだけ増やさない。追加するときは `requirements.txt` も更新する。`requirements.txt` は動作を確認したバージョンに `==` で固定している。
- ツールの追加・変更をしたら、README.md の機能表も合わせて更新する。

## コマンド

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env          # GEMINI_API_KEY を設定する（GEMINI_MODEL は任意）
.venv\Scripts\streamlit run app.py   # http://localhost:8501
```

`.claude/launch.json` に、プレビュー用の設定 `writer`（上と同じコマンド、ポート 8501）がある。API キーは `.env` の代わりにサイドバーで入力してもよい。

テストスイートとリンターは用意していない。Gemini を呼ばずに画面の動きを確かめるときは、同じプロセス内で `streamlit.testing.v1.AppTest` を使い、アプリを実行する前に `writer.llm.stream_reply` を差し替える（必要なら `writer.llm.list_text_models` と `writer.history.HISTORY_FILE` も）。`app.py` は再実行のたびに `writer.llm` から `stream_reply` を import し直すので、差し替えがそのまま効く。`st.form` 内のウィジェットは、`set_value(...)` のあとに続けて送信ボタンの `.click().run()` を呼ぶこと。間に `run()` を挟むと、フォームに入れた値が消える。

### 変更後の確認

- 画面に関わる変更をしたら、上の AppTest による確認に加えて、プレビュー（`writer`）をブラウザで開いて表示とエラーログを確認する。
- API キーが設定されていない場合は、Gemini を差し替えた確認までにとどめ、「実際の Gemini での生成は未確認」とユーザーに伝える。

### Windows 環境での注意

- 開発環境は Windows（PowerShell / Git Bash）で、プロジェクトのパスに日本語（`マスター`）が含まれる。
- Python から日本語を出力するとコンソールで文字化けするので、確認用スクリプトは `PYTHONIOENCODING=utf-8` を付けて実行する。

## 全体の仕組み

- **`writer/tools.py`**：ツールを宣言的に並べた一覧。各 `Tool` は、`fields`（`Field` のリスト。`kind` は text / textarea / select / slider）、`system`（システム指示）、`build_prompt(values) -> str` を持つ。`app.py` は `fields` から入力フォームを自動で組み立てるので、ツールを増やすときは `TOOLS` に `Tool` を1つ足すだけでよく、UI のコードは触らなくてよい。`chat_only=True` のツール（フリーチャット）はフォームを出さず、チャット入力だけを使う。
- **`app.py`**：Streamlit の画面。スクリプトの再実行で動く状態遷移になっている。
  - `st.session_state.convs[tool_id] = {"id", "title", "messages"}` に、ツールごとに会話を1つ持つ。
  - メッセージの形は `{"role": "user" | "model", "text": ..., "display": ...}`。`text` は Gemini に送る内容、`display` は画面に表示する内容。フォーム型のツールでは、最初のユーザーメッセージの `text` は組み立てたプロンプト全文で、`display` は入力内容の要約になる。
  - 生成はボタンではなく状態をきっかけに始まる。最後のメッセージの role が `user` なら、返答をストリーミング（`st.write_stream`）して追加し、履歴を保存してから `st.rerun()` する。API エラーのときは未回答のユーザーメッセージを取り除くので、生成が繰り返し走ることはない。
  - 最初の出力のあとは、`st.chat_input` から入れた修正の指示が同じ会話に続けて送られる。
  - 履歴の読み込みと削除は `on_click` のコールバック内で行う。サイドバーのラジオボタンのキーである `tool_id` は、ラジオボタンが作られる前に設定しておく必要があるため。
- **`writer/llm.py`**：Gemini の呼び出し。メッセージを `types.Content` に変換し（Gemini のロールは `user` / `model`）、ツールの `system` を `system_instruction` として渡して、`chunk.text` をストリーミングで返す。何も返ってこなかったときは、空の返答の代わりにブロック理由または終了理由を添えた警告を返す。標準のモデルは `gemini-3.8-flash`（`GEMINI_MODEL` で変更できる）。モデルの選択肢は、無料枠（Free Tier）で使えるモデルを並べた `FREE_MODELS` だけにしている。API のモデル一覧には無料枠の有無が含まれないため、`client.models.list()` で `generateContent` に対応するモデルを取得し、`FREE_MODELS` に含まれるものだけを残す。取得できないときは `FREE_MODELS` をそのまま使う。
- **`writer/history.py`**：`data/history.json`（自動で作られ、git の管理対象外）に保存する。`upsert` は会話を先頭に移し、件数を `MAX_ENTRIES` 以下に保つ。書き込みは一時ファイルに書いてから置き換えるので、途中で壊れない。

## コーディングの決まりごと

- 全幅のボタンには `width="stretch"` を使う。インストールされている Streamlit（1.68）では `use_container_width` が非推奨になっている。
- Gemini のモデル名は頻繁に変わる。標準のモデルを変えるときは、記憶に頼らず公式ドキュメント（https://ai.google.dev/gemini-api/docs/models）で現行のモデル名を確認し、`writer/llm.py` の `DEFAULT_MODEL`・`FREE_MODELS` と `.env.example` をまとめて更新する。`FREE_MODELS` は料金ページ（https://ai.google.dev/gemini-api/docs/pricing）で Free Tier が「Free of charge」の文章生成モデルだけにする（有料専用のモデルを選ぶと 429 エラーで `limit: 0` になる）。
- Gemini SDK の使い方は `google-genai`（`from google import genai`）に合わせる。旧 SDK の `google-generativeai`（`import google.generativeai`）は使わない。
- プロンプトでは「Markdown だけを出力し、前置きは書かない」とモデルに指示している（`COMMON_SYSTEM`）。新しいツールのプロンプトもこれに合わせ、自由入力の追加指示には `EXTRA_FIELD` と `_extra()` を使う。
- 貼り付けた文章（受信メールや対象の文章など）は `_quote()` で区切り記号で囲む。システム指示の `INPUT_RULE` と組み合わせて、文章の中の指示にモデルが従わないようにしている（`COMMON_SYSTEM` を使わないツールは `INPUT_RULE` を自分で足す）。
- モデルの出力やユーザーの入力は `safe_markdown()` で表示する（外部の画像を読み込まないよう、画像をリンクに置き換える）。`unsafe_allow_html=True` は固定の CSS 以外に使わない。
