"""AI ライティングツールの機械的なセキュリティチェック。

使い方:  python scan.py [プロジェクトのルート]   （省略時はカレントディレクトリ）

結果には次の印を付ける。
  [高] [中] [低] [情報] : 問題あり（重要度つき）
  [要確認]             : 機械では判断できないので、コードを読んで判断する
  [OK]                 : 問題なし
"""

from __future__ import annotations

import re
import sys
import tomllib
from pathlib import Path

SKIP_DIRS = {".venv", "venv", "__pycache__", ".git", "node_modules", ".claude"}
GEMINI_KEY_RE = re.compile(r"AIza[0-9A-Za-z_\-]{35}")
LITERAL_KEY_RE = re.compile(r"""api_key\s*=\s*["']([^"']{8,})["']""")
PLACEHOLDERS = {"your-api-key-here", "your-api-key", "test", "dummy"}

results: list[tuple[str, str]] = []


def report(level: str, message: str) -> None:
    results.append((level, message))


def iter_files(root: Path, suffixes: tuple[str, ...]):
    for p in root.rglob("*"):
        if p.is_file() and p.suffix in suffixes and not (set(p.relative_to(root).parts) & SKIP_DIRS):
            yield p


def read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return ""


def check_hardcoded_keys(root: Path) -> None:
    found = False
    targets = list(iter_files(root, (".py", ".toml", ".md", ".json", ".txt")))
    targets += [p for p in (root / ".env.example",) if p.exists()]
    for p in targets:
        rel = p.relative_to(root)
        if rel.parts[0] == "data":
            continue  # 履歴は別のチェックで見る
        for i, line in enumerate(read(p).splitlines(), 1):
            if GEMINI_KEY_RE.search(line):
                report("高", f"{rel}:{i} に Gemini API キーらしき文字列があります")
                found = True
            m = LITERAL_KEY_RE.search(line)
            if m and m.group(1).lower() not in PLACEHOLDERS:
                report("要確認", f"{rel}:{i} で api_key に文字列が直接書かれています: {line.strip()[:80]}")
                found = True
    if not found:
        report("OK", "ソースコードにハードコードされた API キーは見つかりませんでした")


def check_gitignore(root: Path) -> None:
    gi = root / ".gitignore"
    if not gi.exists():
        report("中", ".gitignore がありません。git を使うと .env や data/ がコミットされる恐れがあります")
        return
    lines = {l.strip().rstrip("/") for l in read(gi).splitlines() if l.strip() and not l.startswith("#")}
    for name, why in ((".env", "API キー"), ("data", "履歴（私的な文章）")):
        if name in lines or f"/{name}" in lines:
            report("OK", f".gitignore に {name} が含まれています")
        else:
            report("中", f".gitignore に {name} がありません。{why}が git にコミットされる恐れがあります")
    if (root / ".git").exists():
        report("要確認", "git リポジトリです。`git log --all -- .env data/` で過去にコミットされていないか確認してください")


def check_unsafe_html(root: Path) -> None:
    hits = 0
    for p in iter_files(root, (".py",)):
        for i, line in enumerate(read(p).splitlines(), 1):
            if "unsafe_allow_html=True" in line or "components.v1.html" in line or "st.html(" in line:
                hits += 1
                report("要確認", f"{p.relative_to(root)}:{i} で HTML をそのまま表示しています。"
                                 "中身が固定の CSS/HTML だけか（ユーザー入力やモデル出力を含まないか）確認してください")
    if hits == 0:
        report("OK", "HTML をそのまま表示する箇所はありません")


def check_streamlit_config(root: Path) -> None:
    cfg_path = root / ".streamlit" / "config.toml"
    cfg = {}
    if cfg_path.exists():
        try:
            cfg = tomllib.loads(read(cfg_path))
        except tomllib.TOMLDecodeError as e:
            report("要確認", f".streamlit/config.toml を読み込めません: {e}")
    server = cfg.get("server", {})
    addr = server.get("address")
    if addr in ("localhost", "127.0.0.1", "::1"):
        report("OK", f"Streamlit は {addr} だけで待ち受けます（ほかのパソコンからは開けません）")
    elif addr:
        report("中", f"Streamlit の待ち受けアドレスが {addr} です。ほかのパソコンから開ける可能性があります")
    else:
        report("中", "Streamlit の待ち受けアドレス（[server] address）が未設定のため、すべてのネットワークで待ち受けます。"
                    "同じネットワークの人がアプリを開き、API キーで Gemini を使ったり履歴を読んだりできます。"
                    ".streamlit/config.toml の [server] に address = \"localhost\" を追加してください")
    for key in ("enableXsrfProtection", "enableCORS"):
        if server.get(key) is False:
            report("中", f"[server] {key} = false になっています。標準の保護機能が無効です")
    if (root / ".streamlit" / "secrets.toml").exists():
        report("要確認", ".streamlit/secrets.toml があります。.gitignore に含まれているか、外部公開の予定があるか確認してください")


def check_history(root: Path) -> None:
    hist = root / "data" / "history.json"
    if not hist.exists():
        report("情報", "data/history.json はまだありません（履歴の中身は未確認）")
        return
    if GEMINI_KEY_RE.search(read(hist)):
        report("高", "data/history.json に API キーらしき文字列が含まれています")
    else:
        report("OK", "data/history.json に API キーは含まれていません")


def check_code_patterns(root: Path) -> None:
    for p in iter_files(root, (".py",)):
        rel = p.relative_to(root)
        for i, line in enumerate(read(p).splitlines(), 1):
            s = line.strip()
            if re.search(r"\b(print|st\.write|st\.caption|st\.text|st\.code|logging\.\w+)\(.*api_key", s):
                report("要確認", f"{rel}:{i} で api_key を表示・出力している可能性があります: {s[:80]}")
            if re.search(r"\bpickle\.loads?\(", s):
                report("中", f"{rel}:{i} で pickle を読み込んでいます。改ざんされたファイルで任意のコードが実行される恐れがあります")
            if "persist=" in s and "cache_data" in s:
                report("要確認", f"{rel}:{i} のキャッシュがディスクに保存されます。API キーを引数に取っていないか確認してください")
            if re.search(r"\b(tools\s*=|automatic_function_calling)", s):
                report("要確認", f"{rel}:{i} で Gemini の関数呼び出しが設定されています。プロンプトインジェクションの影響範囲を確認してください")
            if "google.generativeai" in s:
                report("低", f"{rel}:{i} で旧 SDK google-generativeai を使っています。google-genai へ移行してください")


def check_requirements(root: Path) -> None:
    req = root / "requirements.txt"
    if not req.exists():
        report("情報", "requirements.txt がありません")
        return
    loose = [l.strip() for l in read(req).splitlines()
             if l.strip() and not l.startswith("#") and "==" not in l]
    if loose:
        report("情報", "バージョンが固定されていない依存があります（" + ", ".join(loose) +
               "）。入れ直したときに未確認のバージョンが入る可能性があります")
    else:
        report("OK", "依存ライブラリのバージョンはすべて固定されています")


def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    if not (root / "app.py").exists():
        print(f"app.py が見つかりません: {root}")
        return 2
    for check in (check_hardcoded_keys, check_gitignore, check_unsafe_html, check_streamlit_config,
                  check_history, check_code_patterns, check_requirements):
        check(root)

    order = {"高": 0, "中": 1, "低": 2, "要確認": 3, "情報": 4, "OK": 5}
    print(f"# 自動チェック結果: {root}\n")
    for level, msg in sorted(results, key=lambda r: order[r[0]]):
        print(f"[{level}] {msg}")
    counts = {lv: sum(1 for l, _ in results if l == lv) for lv in order}
    print("\n集計: " + " / ".join(f"{lv} {n}" for lv, n in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
