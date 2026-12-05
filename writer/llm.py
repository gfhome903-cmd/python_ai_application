"""Gemini API の呼び出しまわり。"""

from __future__ import annotations

from typing import Iterator

from google import genai
from google.genai import types

DEFAULT_MODEL = "gemini-3.8-flash"
# 無料枠（Free Tier）で使える文章生成モデル。おすすめ順に並べている。
# 出典: https://ai.google.dev/gemini-api/docs/pricing （2026-12-05 に確認）
# API のモデル一覧には無料枠の有無が含まれないため、この一覧で絞り込む。
# 料金ページで「Free Tier: Free of charge」のモデルが変わったら、ここを更新する。
FREE_MODELS = [
    "gemini-3.8-flash",
    "gemini-4-hydrogen",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3-flash-preview",
    "gemini-2.5-flash-lite",
]


def make_client(api_key: str) -> genai.Client:
    return genai.Client(api_key=api_key)


def list_text_models(api_key: str) -> list[str]:
    """無料枠で使えるモデルのうち、この API キーで generateContent が使えるものを FREE_MODELS の順で返す。"""
    client = make_client(api_key)
    available = set()
    for m in client.models.list():
        if "generateContent" in (m.supported_actions or []):
            available.add((m.name or "").removeprefix("models/"))
    return [name for name in FREE_MODELS if name in available]


def to_contents(messages: list[dict]) -> list[types.Content]:
    """アプリ内の会話履歴 [{role: user|model, text}] を Gemini の contents に変換。"""
    return [
        types.Content(role=m["role"], parts=[types.Part(text=m["text"])])
        for m in messages
    ]


def stream_reply(
    api_key: str,
    model: str,
    system: str,
    messages: list[dict],
    temperature: float | None = None,
) -> Iterator[str]:
    """会話履歴に続く返答をストリーミングでテキスト片ごとに返す。"""
    client = make_client(api_key)
    config = types.GenerateContentConfig(system_instruction=system)
    if temperature is not None:
        config.temperature = temperature

    got_text = False
    last_chunk = None
    for chunk in client.models.generate_content_stream(
        model=model, contents=to_contents(messages), config=config
    ):
        last_chunk = chunk
        if chunk.text:
            got_text = True
            yield chunk.text

    if not got_text:
        reason = ""
        if last_chunk is not None:
            if last_chunk.prompt_feedback and last_chunk.prompt_feedback.block_reason:
                reason = f"（ブロック理由: {last_chunk.prompt_feedback.block_reason}）"
            elif last_chunk.candidates and last_chunk.candidates[0].finish_reason:
                reason = f"（終了理由: {last_chunk.candidates[0].finish_reason}）"
        yield f"⚠️ 応答が空でした{reason}。入力内容を変えて再度お試しください。"
