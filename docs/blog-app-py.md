# Streamlit × Gemini で作る AI ライティングツール：app.py を1行ずつ読み解く

ブログ記事の執筆、メールの返信、文章の要約。こうした「書く」作業を AI に手伝ってもらうツールを、Python と Streamlit と Gemini API で自作しました。

この記事では、画面を担当している `app.py` が何をしているのかを、上から順番に解説します。Streamlit を触ったことがある人なら、「状態の持ち方」や「生成を始めるきっかけ」の作り方が参考になるはずです。

## この記事でわかること

- Streamlit アプリが「毎回上から再実行される」ことを前提にした設計
- `st.session_state` を使って、会話をツールごとに保持する方法
- 入力フォームをコードで自動生成するしくみ
- Gemini の返答をストリーミングで表示し、エラーにも対応する方法

## アプリの全体像

まず、プロジェクトのファイル構成です。`app.py` は画面だけを担当し、ほかの処理は `writer/` フォルダに分けています。

```
app.py              画面（今回の主役）
writer/tools.py     各ツールの入力項目とプロンプト
writer/llm.py       Gemini API の呼び出し
writer/history.py   履歴を JSON ファイルに保存
```

ユーザーから見た流れは次のとおりです。

1. サイドバーでツール（ブログ記事作成、メール返信など）を選ぶ
2. フォームに入力して「生成する」を押す
3. Gemini の返答が少しずつ表示される
4. 「もっと短く」などの追加の指示を入れて、何度でも直す
5. 結果は自動で履歴に保存され、あとから呼び出せる

---

## 大前提：Streamlit は「毎回、上から全部」実行される

コードを読む前に、Streamlit の一番大事な性質を押さえておきます。

Streamlit では、ボタンを押したり文字を入力したりするたびに、**スクリプト全体が1行目から最後まで実行し直されます**。この動きを「再実行（rerun）」と呼びます。

普通の変数は再実行のたびにリセットされます。そこで、残しておきたい値は `st.session_state` に入れます。`app.py` の設計は、すべてこの性質を前提にしています。

---

## 1. 読み込みと初期設定

```python
import streamlit as st
from dotenv import load_dotenv
from google.genai import errors as genai_errors

from writer import history
from writer.llm import DEFAULT_MODEL, FREE_MODELS, list_text_models, stream_reply
from writer.tools import TOOLS, TOOLS_BY_ID, Tool

load_dotenv()

st.set_page_config(page_title="AI ライティングツール", page_icon="✍️", layout="centered")
```

- `load_dotenv()` は、`.env` ファイルに書いた `GEMINI_API_KEY` を環境変数として読み込みます。
- `st.set_page_config()` は、ブラウザのタブに出るタイトルやアイコン、画面のレイアウトを決めます。

続く `st.markdown(..., unsafe_allow_html=True)` では、少しだけ CSS を足しています。上の余白を詰めて、サイドバーの履歴ボタンの文字を左寄せにしています。

## 2. 状態の初期化：会話はツールごとに1つ

```python
ss = st.session_state
ss.setdefault("tool_id", TOOLS[0].id)
ss.setdefault("convs", {})  # tool_id -> {"id", "title", "messages": [...]}
```

`setdefault` は「まだ値がなければ入れる」という意味です。初回の実行でだけ初期値が入り、2回目以降の再実行では今の値が残ります。

- `tool_id`：いま選んでいるツール
- `convs`：ツールごとの会話。たとえば「ブログ記事」で書いている途中に「メール返信」へ移っても、戻ってくれば続きが残っています。

会話の中身（`messages`）は、次の形をしたメッセージのリストです。

```python
{"role": "user" または "model", "text": "...", "display": "..."}
```

`text` は Gemini に送る内容、`display` は画面に表示する内容です。なぜ2つに分けるのかは、あとの「6. メイン画面」の「入力内容の要約」で説明します。

### 会話を操作する小さな関数

```python
def get_conv(tool_id: str) -> dict:
    return ss.convs.setdefault(tool_id, {"id": None, "title": "", "messages": []})

def reset_conv(tool_id: str) -> None:
    ss.convs[tool_id] = {"id": None, "title": "", "messages": []}
```

`get_conv` はツールの会話を取り出し、なければ空の会話を作ります。`reset_conv` は「新規作成」ボタンで呼ばれ、会話を空に戻します。

## 3. 履歴の読み込みと削除は「コールバック」で行う

```python
def load_entry(entry_id: str) -> None:
    entry = history.get(entry_id)
    if not entry or entry["tool_id"] not in TOOLS_BY_ID:
        return
    ss.tool_id = entry["tool_id"]
    ss.convs[entry["tool_id"]] = {
        "id": entry["id"], "title": entry["title"], "messages": entry["messages"],
    }
```

履歴を読み込むと、その会話を作ったツールに画面を切り替えます。ポイントは、この関数を**ボタンの `on_click`（コールバック）として呼んでいる**ことです。

サイドバーのツール選択（ラジオボタン）は `key="tool_id"` で `session_state` とつながっています。Streamlit では、ウィジェットが作られたあとに、そのキーの値をコードから書き換えることはできません。コールバックは再実行が始まる前に動くので、その時点で `tool_id` を変えておけば、ラジオボタンは新しい値で作られます。

削除用の `delete_entry` も同じくコールバックです。削除した会話を画面で開いていた場合は `id` を `None` にしておき、続きを書いたときに新しい履歴として保存されるようにしています。

## 4. モデル一覧はキャッシュする

```python
@st.cache_data(ttl=3600, show_spinner=False)
def available_models(api_key: str) -> list[str]:
    try:
        models = list_text_models(api_key)
    except Exception:  # キー不正・通信エラー時は無料モデルの一覧で代用
        models = []
    return models or FREE_MODELS
```

使える Gemini モデルの一覧は API から取得し、無料枠で使えるモデル（`FREE_MODELS`）だけに絞ります。ただし、再実行のたびに API を呼ぶと遅くなるので、`@st.cache_data(ttl=3600)` で1時間ぶんの結果を使い回します。

キーが間違っていたり通信に失敗したりしたときは、無料モデルの一覧 `FREE_MODELS` をそのまま返します。モデル一覧が取れないだけで画面全体がエラーにならないようにするためです。

## 5. サイドバー：ツール選択・API キー・モデル設定・履歴

```python
with st.sidebar:
    st.radio(
        "ツール",
        options=[t.id for t in TOOLS],
        format_func=lambda tid: TOOLS_BY_ID[tid].label,
        key="tool_id",
        label_visibility="collapsed",
    )
```

ラジオボタンの選択肢にはツールの ID（`"blog"` など）を渡し、`format_func` で「📝 ブログ記事作成」のような表示名に変えています。中では ID で扱い、画面には分かりやすい名前を出すという分け方です。

API キーは、`.env` にあればそれを使い、なければパスワード入力欄を表示します。

```python
env_key = os.getenv("GEMINI_API_KEY", "").strip()
if env_key:
    api_key = env_key
    st.caption("🔑 API キー: .env から読み込み済み")
else:
    api_key = st.text_input("Gemini API キー", type="password", ...).strip()
```

「⚙️ モデル設定」では、モデルと temperature（創造性）を選べます。`.env` の `GEMINI_MODEL` で指定したモデルが一覧になければ先頭に足して、必ず選べるようにしています。

最後に、履歴を新しい順に30件まで並べます。1件ごとに「開く」ボタンと「🗑」ボタンを横に並べ、どちらも先ほどのコールバックにつないでいます。

## 6. メイン画面：フォームを自動で組み立てる

### 入力欄を作る `render_field`

```python
def render_field(f, key: str):
    if f.kind == "textarea":
        return st.text_area(f.label, key=key, placeholder=f.placeholder, height=f.height, ...)
    if f.kind == "select":
        idx = f.options.index(f.default) if f.default in f.options else 0
        return st.selectbox(f.label, f.options, index=idx, key=key, ...)
    if f.kind == "slider":
        ...
        return st.slider(f.label, f.min_value, f.max_value, default, f.step, key=key, ...)
    return st.text_input(f.label, key=key, placeholder=f.placeholder, ...)
```

このアプリには11種類のツールがありますが、ツールごとに画面のコードは書いていません。各ツールの入力項目は `writer/tools.py` にデータとして定義してあり、`render_field` がその種類（`kind`）を見て、合う入力欄を作ります。

そのため、新しいツールを追加するときは `tools.py` に定義を1つ足すだけで済み、`app.py` は変えなくてよいのです。

### 入力内容の要約 `summarize_inputs`

フォームから組み立てたプロンプトは、指示や出力形式まで含むので長くなります。それをそのまま画面に出すと読みにくいので、画面には「記事のテーマ：〇〇」のような入力内容の要約を表示します。

これが、メッセージに `text`（Gemini に送る全文）と `display`（画面用の要約）の2つを持たせている理由です。長い入力は300文字で切り、複数行の入力は引用の形で表示します。

### フォームの送信

```python
if not tool.chat_only:
    with st.form(key=f"form_{tool.id}", border=True):
        values = {f.key: render_field(f, f"{tool.id}__{f.key}") for f in tool.fields}
        submitted = st.form_submit_button(f"✨ {tool.button_label}", type="primary", width="stretch")
    if submitted:
        missing = [f.label for f in tool.fields if f.required and not str(values.get(f.key) or "").strip()]
        if missing:
            st.warning("入力してください： " + "、".join(missing))
        ...
        else:
            start_conv(title, {
                "role": "user",
                "text": tool.build_prompt(values),
                "display": summarize_inputs(values),
            })
```

`st.form` で囲むと、中の入力欄を変えても再実行は起きず、送信ボタンを押したときにまとめて値が届きます。文字を打つたびに再実行されないので、動作が軽くなります。

送信されたら、必須項目が空でないかを確認します。問題がなければ `start_conv` で新しい会話を始め、最初のメッセージとしてプロンプトを入れます。

**ここではまだ Gemini を呼んでいません。** 会話に「未回答のメッセージ」を足しただけです。実際の生成は、最後の「9. 返答の生成」で行います。

## 7. チャット入力：生成後に追加の指示で直す

```python
user_input = None
if tool.chat_only:
    user_input = st.chat_input("文章について何でも相談できます…")
elif conv["messages"]:
    user_input = st.chat_input("追加の指示で修正できます（例：もっと短く／結論を先に…）")
```

- フリーチャットでは、チャット入力欄が唯一の入力方法です。
- そのほかのツールでは、一度生成したあとにだけ入力欄が出て、「もっと短く」などの指示を同じ会話に続けられます。

入力があれば、ユーザーのメッセージとして会話の最後に足します。ここでも Gemini はまだ呼びません。

## 8. 会話の表示

```python
for i, m in enumerate(messages):
    if m["role"] == "user":
        with st.chat_message("user"):
            if i == 0 and not tool.chat_only:
                with st.expander("入力内容", expanded=False):
                    st.markdown(m["display"])
            else:
                st.markdown(m["display"])
    else:
        with st.chat_message("assistant", avatar="✍️"):
            st.markdown(m["text"])
            render_output_actions(m["text"], i)
```

`st.chat_message` を使うと、チャットアプリのような吹き出しで表示できます。フォームから送った最初のメッセージは、折りたたみ（`expander`）に入れて画面をすっきりさせています。

AI の返答の下には、`render_output_actions` で次の3つを付けます。

- 文字数の表示
- Markdown ファイルとしてダウンロードするボタン
- コピー用のテキスト（`st.code` には右上にコピーボタンが付きます）

## 9. 返答の生成：ボタンではなく「状態」で始める

いよいよ Gemini を呼ぶ部分です。

```python
if messages and messages[-1]["role"] == "user" and api_key:
    with st.chat_message("assistant", avatar="✍️"):
        try:
            api_messages = [{"role": m["role"], "text": m["text"]} for m in messages]
            reply = st.write_stream(stream_reply(api_key, model, tool.system, api_messages, temperature))
        except genai_errors.APIError as e:
            messages.pop()
            if not messages:
                conv["id"] = None
            st.error(f"Gemini API エラー（{e.code}）: {e.message}")
        except Exception as e:
            messages.pop()
            ...
        else:
            messages.append({"role": "model", "text": reply, "display": reply})
            history.upsert(conv["id"], tool.id, tool.name, conv["title"], model, messages)
            st.rerun()
```

このアプリでいちばん大事な設計がここにあります。

**「最後のメッセージがユーザーのもの＝まだ返事をしていない」なら返答を作る**、という条件だけで生成を始めています。フォームの送信でも、チャット入力でも、やることは「会話にユーザーのメッセージを足す」だけです。生成の処理はこの1か所にまとまっているので、入口が増えてもコードが重複しません。

### ストリーミング表示

`stream_reply` は、Gemini の返答を少しずつ返すジェネレーターです。`st.write_stream` に渡すと、届いた文字から順に画面に表示し、最後に全文を返してくれます。長い記事でも待たされている感じがしません。

### エラーのときは、未回答のメッセージを取り除く

API エラーや通信エラーが起きたら、`messages.pop()` で最後のユーザーメッセージを取り除きます。

これをしないと、会話の最後がユーザーのメッセージのまま残り、次の再実行でまた生成が始まって、エラーが繰り返されてしまいます。取り除いておけば、ユーザーが入力を見直して送り直せます。

### 成功したら保存して再実行

返答を会話に足したら、`history.upsert` で `data/history.json` に保存します。最後の `st.rerun()` で画面を描き直すと、いま生成した返答にもダウンロードボタンやコピー用テキストが付いた状態で表示されます。

---

## まとめ

`app.py` のポイントを振り返ります。

| ポイント | やっていること |
|---|---|
| 再実行を前提にする | 残したい値はすべて `st.session_state` に入れる |
| 会話はツールごと | `convs[tool_id]` で、ツールを切り替えても続きが残る |
| フォームは自動生成 | `tools.py` の定義から `render_field` が入力欄を作る |
| 送る内容と見せる内容を分ける | `text` と `display` の2つを持たせる |
| 生成は状態で始める | 最後がユーザーのメッセージなら生成。入口が増えても処理は1か所 |
| エラーに強く | 失敗したら未回答のメッセージを取り除き、繰り返しを防ぐ |

Streamlit は短いコードで画面を作れる反面、「毎回上から実行される」ことを意識しないと、状態がずれたり処理が二重に走ったりしがちです。会話の状態をひとつのリストにまとめ、その状態を見て次の動きを決める、という形にしておくと、機能を増やしても見通しよく保てます。

次は、PDF やファイルを読み込んで要約する機能や、よく使う設定を保存しておく機能などを足してみるのも面白いと思います。
