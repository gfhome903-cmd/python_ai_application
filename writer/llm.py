"""Gemini API の呼び出しまわり。"""

from __future__ import annotations

from typing import Iterator

from google import genai
from google.genai import types

DEFAULT_MODEL = "gemini-3.8-flash"
# API からモデル一覧が取れなかったときの候補
FALLBACK_MODELS = [
    "gemini-3.8-flash",
    "gemini-3.7-flash",
    "gemini-3.5-flash-lite",
    "gemini-flash-latest",
]


def make_client(api_key: str) -> genai.Client:
    return genai.Client(api_key=api_key)


def list_text_models(api_key: str) -> list[str]:
    """generateContent に対応した Gemini モデル名の一覧（"models/" は除く）。"""
    client = make_client(api_key)
    names = []
    for m in client.models.list():
        actions = m.supported_actions or []
        name = (m.name or "").removeprefix("models/")
        if "generateContent" in actions and name.startswith("gemini") and "image" not in name \
                and "tts" not in name and "embedding" not in name:
            names.append(name)
    return sorted(set(names), reverse=True)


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
