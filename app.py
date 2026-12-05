"""AI ライティングツール（Streamlit + Gemini API）

起動:  streamlit run app.py
"""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime

import streamlit as st
from dotenv import load_dotenv
from google.genai import errors as genai_errors

from writer import history
from writer.llm import DEFAULT_MODEL, FREE_MODELS, list_text_models, stream_reply
from writer.tools import TOOLS, TOOLS_BY_ID, Tool

load_dotenv()
logger = logging.getLogger(__name__)

st.set_page_config(page_title="AI ライティングツール", page_icon="✍️", layout="centered")

st.markdown(
    """
    <style>
    .block-container { padding-top: 2rem; }
    div[data-testid="stSidebar"] button[kind="secondary"] { text-align: left; justify-content: flex-start; }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------- 状態の初期化
ss = st.session_state
ss.setdefault("tool_id", TOOLS[0].id)
ss.setdefault("convs", {})  # tool_id -> {"id", "title", "messages": [{role, text, display}]}


def get_conv(tool_id: str) -> dict:
    return ss.convs.setdefault(tool_id, {"id": None, "title": "", "messages": []})


def reset_conv(tool_id: str) -> None:
    ss.convs[tool_id] = {"id": None, "title": "", "messages": []}


def load_entry(entry_id: str) -> None:
    entry = history.get(entry_id)
    if not entry or entry["tool_id"] not in TOOLS_BY_ID:
        return
    ss.tool_id = entry["tool_id"]
    ss.convs[entry["tool_id"]] = {
        "id": entry["id"], "title": entry["title"], "messages": entry["messages"],
    }


def delete_entry(entry_id: str) -> None:
    history.delete(entry_id)
    for conv in ss.convs.values():
        if conv["id"] == entry_id:
            conv["id"] = None


@st.cache_data(ttl=3600, show_spinner=False)
def available_models(api_key: str) -> list[str]:
    try:
        models = list_text_models(api_key)
    except Exception:  # キー不正・通信エラー時は無料モデルの一覧で代用
        models = []
    return models or FREE_MODELS


# ---------------------------------------------------------------- サイドバー
with st.sidebar:
    st.title("✍️ AI ライティング")

    st.radio(
        "ツール",
        options=[t.id for t in TOOLS],
        format_func=lambda tid: TOOLS_BY_ID[tid].label,
        key="tool_id",
        label_visibility="collapsed",
    )

    st.divider()
    env_key = os.getenv("GEMINI_API_KEY", "").strip()
    if env_key:
        api_key = env_key
        st.caption("🔑 API キー: .env から読み込み済み")
    else:
        api_key = st.text_input(
            "Gemini API キー", type="password",
            help="https://aistudio.google.com/apikey で取得できます。"
                 ".env に GEMINI_API_KEY を書いておくと毎回の入力が不要になります。",
        ).strip()

    with st.expander("⚙️ モデル設定", expanded=False):
        preferred = os.getenv("GEMINI_MODEL", DEFAULT_MODEL)
        # 選択肢は無料枠で使えるモデルだけ。GEMINI_MODEL が無料でないモデルなら最初のモデルを選ぶ
        models = available_models(api_key) if api_key else FREE_MODELS
        if preferred not in models:
            preferred = DEFAULT_MODEL if DEFAULT_MODEL in models else models[0]
        model = st.selectbox("モデル", models, index=models.index(preferred),
                             help="無料枠（Free Tier）で使えるモデルだけを表示しています。")
        temperature = st.slider(
            "創造性（temperature）", 0.0, 2.0, 1.0, 0.1,
            help="高いほど多様で大胆な表現、低いほど安定した表現になります。Gemini 3 系は 1.0 推奨。",
        )

    st.divider()
    st.subheader("🕘 履歴")
    entries = history.load_all()
    if not entries:
        st.caption("まだ履歴はありません。")
    for e in entries[:30]:
        t = TOOLS_BY_ID.get(e["tool_id"])
        icon = t.icon if t else "📄"
        col1, col2 = st.columns([6, 1])
        col1.button(
            f"{icon} {e['title'][:22]}",
            key=f"load_{e['id']}",
            help=f"{e['tool_name']} ・ {e['updated_at']}",
            on_click=load_entry, args=(e["id"],),
            width="stretch",
        )
        col2.button("🗑", key=f"del_{e['id']}", on_click=delete_entry, args=(e["id"],), help="削除")


# ---------------------------------------------------------------- メイン画面
tool: Tool = TOOLS_BY_ID[ss.tool_id]
conv = get_conv(tool.id)

head_l, head_r = st.columns([5, 1.3])
head_l.header(tool.label)
head_l.caption(tool.description)
if conv["messages"]:
    head_r.write("")
    head_r.button("🆕 新規作成", on_click=reset_conv, args=(tool.id,), width="stretch")

if not api_key:
    st.info("サイドバーで Gemini API キーを入力するか、`.env` に `GEMINI_API_KEY` を設定してください。")


def render_field(f, key: str):
    if f.kind == "textarea":
        return st.text_area(f.label, key=key, placeholder=f.placeholder, height=f.height, help=f.help or None)
    if f.kind == "select":
        idx = f.options.index(f.default) if f.default in f.options else 0
        return st.selectbox(f.label, f.options, index=idx, key=key, help=f.help or None)
    if f.kind == "slider":
        default = f.default if f.default is not None else f.min_value
        return st.slider(f.label, f.min_value, f.max_value, default, f.step, key=key, help=f.help or None)
    return st.text_input(f.label, key=key, placeholder=f.placeholder, help=f.help or None)


def summarize_inputs(values: dict) -> str:
    lines = []
    for f in tool.fields:
        v = values.get(f.key)
        if v in ("", None):
            continue
        s = str(v)
        if len(s) > 300:
            s = s[:300] + "…"
        if "\n" in s:
            lines.append(f"**{f.label}**\n\n> " + s.replace("\n", "\n> "))
        else:
            lines.append(f"**{f.label}**: {s}")
    return "\n\n".join(lines)


def start_conv(title: str, first_msg: dict) -> None:
    conv["id"] = history.new_id()
    conv["title"] = title
    conv["messages"] = [first_msg]


# --- 入力フォーム（チャット専用ツール以外）
if not tool.chat_only:
    with st.form(key=f"form_{tool.id}", border=True):
        values = {f.key: render_field(f, f"{tool.id}__{f.key}") for f in tool.fields}
        submitted = st.form_submit_button(f"✨ {tool.button_label}", type="primary", width="stretch")
    if submitted:
        missing = [f.label for f in tool.fields if f.required and not str(values.get(f.key) or "").strip()]
        if missing:
            st.warning("入力してください： " + "、".join(missing))
        elif not api_key:
            st.warning("API キーが設定されていません。")
        else:
            first_required = next((values[f.key] for f in tool.fields if f.required), tool.name)
            title = " ".join(str(first_required).split())[:40]
            start_conv(title, {
                "role": "user",
                "text": tool.build_prompt(values),
                "display": summarize_inputs(values),
            })

# --- チャット入力（フリーチャット、または生成後の修正指示）
user_input = None
if tool.chat_only:
    user_input = st.chat_input("文章について何でも相談できます（例：この文章をもっと魅力的にして → 本文を貼り付け）")
elif conv["messages"]:
    user_input = st.chat_input("追加の指示で修正できます（例：もっと短く／結論を先に／敬語を少しくだけて）")

if user_input:
    if not api_key:
        st.warning("API キーが設定されていません。")
    else:
        msg = {"role": "user", "text": user_input, "display": user_input}
        if conv["id"] is None and not conv["messages"]:
            start_conv(" ".join(user_input.split())[:40], msg)
        else:
            if conv["id"] is None:  # 履歴から削除済みの会話を続ける場合
                conv["id"] = history.new_id()
            conv["messages"].append(msg)


# --- 会話の表示
MD_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)[^)]*\)")


def safe_markdown(text: str) -> None:
    """Markdown を表示する。画像は外部 URL を勝手に読み込まないよう、リンクに置き換える。"""
    st.markdown(MD_IMAGE_RE.sub(lambda m: f"[🖼 画像: {m.group(1) or '無題'}]({m.group(2)})", text))


def render_output_actions(text: str, idx: int) -> None:
    c1, c2 = st.columns([1, 1])
    c1.caption(f"{len(text):,} 文字")
    c2.download_button(
        "⬇️ Markdown で保存", data=text.encode("utf-8"),
        file_name=f"{tool.id}_{datetime.now():%Y%m%d_%H%M}.md", mime="text/markdown",
        key=f"dl_{tool.id}_{idx}", width="stretch",
    )
    with st.expander("📋 コピー用テキスト"):
        st.code(text, language="markdown", wrap_lines=True)


messages = conv["messages"]
for i, m in enumerate(messages):
    if m["role"] == "user":
        with st.chat_message("user"):
            if i == 0 and not tool.chat_only:
                with st.expander("入力内容", expanded=False):
                    safe_markdown(m["display"])
            else:
                safe_markdown(m["display"])
    else:
        with st.chat_message("assistant", avatar="✍️"):
            safe_markdown(m["text"])
            render_output_actions(m["text"], i)

# --- 未回答のメッセージがあれば生成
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
        except Exception as e:  # 通信エラーなど
            # 詳しい内容（内部のパスなど）はターミナルのログにだけ出し、画面には種類だけを表示する
            logger.exception("返答の生成中にエラーが発生しました")
            messages.pop()
            if not messages:
                conv["id"] = None
            st.error(f"エラーが発生しました（{type(e).__name__}）。詳しい内容はターミナルのログを確認してください。")
        else:
            reply = reply if isinstance(reply, str) else "".join(map(str, reply))
            messages.append({"role": "model", "text": reply, "display": reply})
            history.upsert(conv["id"], tool.id, tool.name, conv["title"], model, messages)
            st.rerun()
