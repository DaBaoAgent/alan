# -*- coding: utf-8 -*-
"""配音前稿件校对：重复词 / 同义赘述 / 错词 / 标点异常。

为什么单独一步：TTS 不挑词，稿子里重复的词、说两遍的同一件事、写错的字，
它会一字不差地念出来，听感就是啰嗦和念错。这类问题读稿脚本查不出，必须在
合成前按行审一遍。

位置：read_script 之后、pronounce / voice 之前（voice 步骤会自动先跑）。

硬项（退出码 2，配音拦下）：
  1. 错词表命中（references/script_audit_rules.json 的 errors）
  2. 同义赘述词对同时出现（synonym_pairs）
  3. 完全相同或几乎相同的句子重复（相邻相似度 ≥0.82、或全篇重复句）

软提示（只报告）：
  - 同一段落内 4~8 字短语反复出现（≥3 次）
  - 相邻两次用到同一个 2 字词（如「嘿嘿」「虎虎生风」）
  - 标点异常：半角冒号/逗号/分号夹在汉字之间、连续重复标点、阿拉伯数字残留

用法：
    python scripts/edit/script_audit.py --work "D:\\@kaifa\\Alan\\films\\某片"
    python scripts/edit/script_audit.py --text 稿.txt --fix --apply
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from difflib import SequenceMatcher
from datetime import datetime
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from common import build_dir, clean_lines, read_text_any, write_json, write_text_utf8  # noqa: E402
else:
    from .common import build_dir, clean_lines, read_text_any, write_json, write_text_utf8  # noqa: E402

RULES = Path(__file__).resolve().parents[2] / "references" / "script_audit_rules.json"

CJK = re.compile(r"[\u4e00-\u9fff]")
NGRAM_CAP = 60          # 单条提示最多列几个词组
ADJ_SIMILAR = 0.82      # 相邻句相似度阈值（低于这个算「像但不同」，不算重复）
PUNCT_ANOMALY = [
    (re.compile(r"(?<=[\u4e00-\u9fff])[,;:](?=[\u4e00-\u9fff])"), "半角标点夹在汉字之间"),
    (re.compile(r"[，。！？]{2,}"), "连续重复标点"),
]
# 阿拉伯数字不在这里查：读法门禁 pronounce_gate 会统一转中文，重复报一遍只是噪声。


def load_rules(path: Path = RULES) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def norm(s: str) -> str:
    return re.sub(r"[^\u4e00-\u9fff]", "", s)


# ---------------------------------------------------------------- 检测

def find_errors(text: str, rules: dict) -> list[dict]:
    rows = []
    for item in rules.get("errors") or []:
        wrong = item.get("wrong")
        if not wrong or wrong not in text:
            continue
        for idx, raw in enumerate(text.splitlines(), start=1):
            if wrong in raw:
                rows.append({
                    "kind": "错词",
                    "word": wrong,
                    "right": item.get("right", ""),
                    "why": item.get("why", ""),
                    "action": item.get("action", "replace"),
                    "line": idx,
                    "context": raw.strip()[:48],
                })
    return rows


def find_synonym_pairs(text: str, rules: dict) -> list[dict]:
    rows = []
    for pair in rules.get("synonym_pairs") or []:
        a, b = pair.get("a", ""), pair.get("b", "")
        if a and b and a in text and b in text:
            rows.append({"kind": "同义赘述", "a": a, "b": b, "why": pair.get("why", "")})
    return rows


def split_sents(text: str) -> list[tuple[int, str]]:
    out = []
    for idx, raw in enumerate(text.splitlines(), start=1):
        for s in re.split(r"(?<=[。！？!?])", raw.strip()):
            s = s.strip()
            if norm(s):
                out.append((idx, s))
    return out


def find_duplicate_sentences(sents: list[tuple[int, str]]) -> tuple[list[dict], list[dict]]:
    """完全相同句（全篇）与相邻高相似句。"""
    exact: list[dict] = []
    counter: Counter = Counter()
    first_line: dict[str, int] = {}
    for line, s in sents:
        key = norm(s)
        if len(key) < 6:
            continue
        counter[key] += 1
        first_line.setdefault(key, line)
    for key, n in counter.items():
        if n >= 2:
            exact.append({"kind": "重复句", "text": key, "count": n, "line": first_line[key]})

    adjacent: list[dict] = []
    for i in range(len(sents) - 1):
        a, b = norm(sents[i][1]), norm(sents[i + 1][1])
        if len(a) < 8 or len(b) < 8:
            continue
        if a == b:
            continue
        ratio = SequenceMatcher(None, a, b, autojunk=False).ratio()
        if ratio >= ADJ_SIMILAR:
            adjacent.append({
                "kind": "相邻重复", "ratio": round(ratio, 2),
                "line": sents[i][0], "a": sents[i][1][:40], "b": sents[i + 1][1][:40],
            })
    return exact, adjacent


def find_repeated_phrases(text: str, stopwords: list[str], min_count: int = 3) -> list[dict]:
    """在一段行内统计 4~8 字短语，出现 ≥min_count 的列出来（跳过常用连接词）。"""
    flat = [re.sub(r"[\s，。！？、；：,.!?;:…—\-（）()“”‘’\"《》<>\[\]【】]", "", l) for l in clean_lines(text)]
    flat = [l for l in flat if l]
    stop = set(stopwords)
    counts: Counter = Counter()
    for line in flat:
        for n in range(4, 9):
            for i in range(len(line) - n + 1):
                gram = line[i:i + n]
                if len(CJK.findall(gram)) < n:
                    continue
                if gram in stop:
                    continue
                counts[gram] += 1
    # 只保留「不可再被更长的高频片段覆盖」的词组，避免 4 字、5 字、6 字重复报同一条
    rows: list[dict] = []
    seen: set[str] = set()
    for gram, n in counts.most_common():
        if n < min_count or len(rows) >= NGRAM_CAP:
            break
        if any(gram in s for s in seen):
            continue
        seen.add(gram)
        rows.append({"kind": "高频词组", "phrase": gram, "count": n})
    return rows


def find_shared_phrase(sents: list[tuple[int, str]], min_len: int = 4) -> list[dict]:
    """相邻两句共用一段 ≥min_len 字的原话 → 同一句意思说了两遍。

    比按 2 字词统计准得多：只有整段照搬（「抱着奖杯」「虎虎生风」这类）才报，
    不会把「保龄/龄球」这种同词内部的重叠算成重复。
    """
    rows: list[dict] = []
    for i in range(len(sents) - 1):
        a, b = norm(sents[i][1]), norm(sents[i + 1][1])
        if len(a) < min_len or len(b) < min_len:
            continue
        match = SequenceMatcher(None, a, b, autojunk=False).find_longest_match(
            0, len(a), 0, len(b))
        if match.size >= min_len:
            phrase = a[match.a:match.a + match.size]
            rows.append({"kind": "相邻句共用", "phrase": phrase, "length": match.size,
                         "line": sents[i][0], "a": sents[i][1][:40], "b": sents[i + 1][1][:40]})
    return rows


def find_punct(text: str) -> list[dict]:
    rows = []
    for pattern, why in PUNCT_ANOMALY:
        for idx, raw in enumerate(text.splitlines(), start=1):
            for m in pattern.finditer(raw):
                rows.append({"kind": "标点异常", "why": why, "token": m.group(0), "line": idx,
                             "context": raw.strip()[:48]})
    return rows


# ---------------------------------------------------------------- 改写

def tidy_punct(text: str) -> str:
    """删词之后收拾标点：不留下「，。」「、，」这类残迹。"""
    text = re.sub(r"[，、,]\s*[。！？]", lambda m: m.group(0)[-1], text)
    text = re.sub(r"[，、,]{2,}", "，", text)
    text = re.sub(r"（\s*）|\(\)", "", text)
    return text


def apply_fixes(text: str, errors: list[dict], synonym_pairs: list[dict]) -> tuple[str, list[dict]]:
    changes: list[dict] = []
    for item in errors:
        word = item["word"]
        if word not in text:
            continue
        if item.get("action") == "delete":
            text = text.replace(word, "")
            changes.append({"from": word, "to": "（删除）", "why": item.get("why", "")})
        elif item.get("right"):
            text = text.replace(word, item["right"])
            changes.append({"from": word, "to": item["right"], "why": item.get("why", "")})
    # 同义赘述：删掉后出现的那个短词（如「生肉自翻，无肉自翻」→「生肉自翻」）
    for pair in synonym_pairs:
        a, b = pair.get("a", ""), pair.get("b", "")
        if not (a and b and a in text and b in text):
            continue
        if len(b) <= len(a) and b in text:
            for sep in ("，", "、", " ", "。", ","):
                text = text.replace(f"{sep}{b}", "", 1)
            if b in text:
                text = text.replace(b, "", 1)
            changes.append({"from": b, "to": "（删除）", "why": pair.get("why", "")})
        else:
            text = text.replace(a, "", 1)
            changes.append({"from": a, "to": "（删除）", "why": pair.get("why", "")})
    if changes:
        text = tidy_punct(text)
    return text, changes


# ---------------------------------------------------------------- 报告

def render_md(payload: dict) -> str:
    lines = [
        f"# 配音前稿件校对 · {payload['name']}",
        "",
        f"- 稿子：`{payload['text']}`",
        f"- 篇幅：{payload['chars']} 字 / {payload['sentences']} 句",
        f"- 结论：**{payload['status']}**"
        + ("" if payload["status"] == "PASS" else "（配音已拦下，处理完再跑）"),
        "",
    ]
    block = payload["blocking"]
    if block:
        lines += ["## 1. 必须处理（硬项）", "", "| 类型 | 内容 | 行 | 说明 |", "|---|---|---|---|"]
        for b in block:
            if b["kind"] == "错词":
                lines.append(f"| 错词 | {b['word']} → {b['right'] or '删除'} | {b['line']} | {b['why']} |")
            elif b["kind"] == "同义赘述":
                lines.append(f"| 同义赘述 | 「{b['a']}」与「{b['b']}」同时出现 | - | {b['why']} |")
            elif b["kind"] == "重复句":
                lines.append(f"| 重复句 | {b['text'][:30]}（{b['count']} 次） | {b['line']} | 同一句说了多遍 |")
            else:
                lines.append(f"| 相邻重复 | {b['a'][:20]} / {b['b'][:20]} | {b['line']} | 相似度 {b.get('ratio')} |")
        lines.append("")

    if payload["changes"]:
        lines += ["## 2. 已改写", "", "| 原 | 改 | 原因 |", "|---|---|---|"]
        for c in payload["changes"]:
            lines.append(f"| {c['from']} | {c['to']} | {c['why']} |")
        lines.append("")

    lines += ["## 3. 提示（不拦，人工看一眼）", ""]
    hints = payload["hints"]
    if hints:
        lines += ["| 类型 | 内容 | 行 |", "|---|---|---|"]
        for h in hints:
            if h["kind"] == "高频词组":
                lines.append(f"| 高频词组 | {h['phrase']}（{h['count']} 次） | - |")
            elif h["kind"] == "相邻句共用":
                lines.append(f"| 相邻句共用 | {h['phrase']}（{h['length']} 字） | {h['line']} |")
            elif h["kind"] == "标点异常":
                lines.append(f"| 标点异常 | {h['token']} {h['why']} | {h['line']} |")
            else:
                lines.append(f"| {h['kind']} | {h.get('text', '')} | {h.get('line', '-')} |")
    else:
        lines.append("无")
    lines += [
        "",
        "> 硬项口径：错词表命中、同义赘述、重复句一律拦；高频词组与重复用词只提示。",
        "> 规则库 `references/script_audit_rules.json`，新踩的坑往 errors / synonym_pairs 里加。",
    ]
    return "\n".join(lines) + "\n"


def run_audit(text_path: Path, out_dir: Path, fix: bool = True, apply: bool = False,
              name: str = "") -> dict:
    text = read_text_any(text_path)
    rules = load_rules()
    errors = find_errors(text, rules)
    pairs = find_synonym_pairs(text, rules)
    sents = split_sents(text)
    dup, adj = find_duplicate_sentences(sents)

    blocking: list[dict] = errors + pairs + dup + adj
    changes: list[dict] = []
    if fix and blocking:
        text, changes = apply_fixes(text, errors, pairs)
        if apply and changes:
            write_text_utf8(text_path, text)
            # 改完重扫一遍，剩下的重复句才算真硬项
            errors = find_errors(text, rules)
            pairs = find_synonym_pairs(text, rules)
            sents = split_sents(text)
            dup, adj = find_duplicate_sentences(sents)
            blocking = errors + pairs + dup + adj

    hints = (find_repeated_phrases(text, rules.get("common_phrases") or [])
             + find_shared_phrase(sents)
             + find_punct(text))

    payload = {
        "name": name or text_path.parent.parent.name,
        "text": str(text_path),
        "checked_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "chars": len(norm(text)),
        "sentences": len(sents),
        "status": "FAIL" if blocking else "PASS",
        "blocking": blocking,
        "changes": changes,
        "hints": hints,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    write_json(out_dir / "script_audit.json", payload)
    write_text_utf8(out_dir / "script_audit.md", render_md(payload))
    return payload


def summary(payload: dict) -> str:
    kinds = Counter(b["kind"] for b in payload["blocking"])
    detail = "、".join(f"{k} {v}" for k, v in kinds.items()) or "无"
    return (f"稿件校对 {payload['status']}：硬项 {len(payload['blocking'])}（{detail}）/ "
            f"改写 {len(payload['changes'])} / 提示 {len(payload['hints'])}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="配音前稿件校对：重复词/错词")
    ap.add_argument("--work", help="片目录（默认审 <work>/build/配音稿.txt，没有就审定稿）")
    ap.add_argument("--text", help="显式指定稿子")
    ap.add_argument("--out-dir", help="报告目录，默认 <build>")
    ap.add_argument("--fix", dest="fix", action="store_true", default=True,
                    help="按规则库生成改写建议（默认开）")
    ap.add_argument("--no-fix", dest="fix", action="store_false")
    ap.add_argument("--apply", action="store_true", help="把改写直接写回稿子（只对 build 派生稿安全）")
    ap.add_argument("--name", default="")
    args = ap.parse_args(argv)

    work = Path(args.work).resolve() if args.work else None
    if args.text:
        text = Path(args.text)
    elif work:
        text = build_dir(work) / "配音稿.txt"
        if not text.exists():
            text = work / "口播稿_定稿.txt"
    else:
        raise SystemExit("需要 --work 或 --text")
    if not text.exists():
        raise SystemExit(f"找不到稿子 {text}：先跑 alan_edit.py script")

    out_dir = Path(args.out_dir) if args.out_dir else (
        text.parent if text.parent.name == "build" else build_dir(text.parent))
    payload = run_audit(text, out_dir, fix=args.fix, apply=args.apply,
                        name=args.name or (work.name if work else ""))
    print(summary(payload))
    print(f"  报告 : {out_dir / 'script_audit.md'}")
    if payload["blocking"]:
        print("  [FAIL] 硬项未清，配音步骤会拦下：")
        for b in payload["blocking"][:10]:
            if b["kind"] == "错词":
                print(f"    - 错词 {b['word']} → {b['right'] or '删除'}（第 {b['line']} 行）")
            elif b["kind"] == "同义赘述":
                print(f"    - 同义赘述 「{b['a']}」+「{b['b']}」")
            elif b["kind"] == "重复句":
                print(f"    - 重复句（{b['count']} 次）：{b['text'][:30]}")
            else:
                print(f"    - 相邻重复（{b.get('ratio')}）：{b['a'][:20]} / {b['b'][:20]}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
