# -*- coding: utf-8 -*-
"""配音前读法门禁：多音字 / 生僻字 / 成语 / 外国人名连读 / 阿拉伯数字。

位置：read_script 之后、voice 之前。核对 build/配音稿.txt，输出
build/pronounce_gate.md（人看的核对表）与 build/pronounce_gate.json（机器读）。

硬拦项（退出码 2）：
  1. 阿拉伯数字残留（自动改写成中文后仍出现）
  2. 英文/拉丁字母未音读（TTS 会按字母念，须写中文或进 preset speak_fixes）
  3. 字库外生僻字（CJK 扩展 A/B/兼容区）
  4. 间隔号不在两个汉字之间（strip_name_dots 去不掉，人名会被拆开读）

软提示（不拦）：多音字词、成语、生僻字逐个给出正确读法与行号，供人确认后定稿。

用法：
    python scripts/edit/pronounce_gate.py --work "D:\\@kaifa\\Alan\\films\\某片" --fix
    python scripts/edit/pronounce_gate.py --text build\\配音稿.txt --no-fix
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from common import ALAN_ROOT, build_dir, char_count, read_text_any, write_json, write_text_utf8  # noqa: E402
else:
    from .common import ALAN_ROOT, build_dir, char_count, read_text_any, write_json, write_text_utf8  # noqa: E402

LEXICON = Path(__file__).resolve().parents[2] / "references" / "pronounce_lexicon.json"

CN_DIGITS = "零一二三四五六七八九"
CN_UNITS = ("", "十", "百", "千")

CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002a6df]")
CJK_EXT = re.compile(r"[\u3400-\u4dbf\uf900-\ufaff\U00020000-\U0002a6df]")
DOT = re.compile(r"[\u00b7\u2027\u2022\u30fb]")
DIGITS = re.compile(r"[0-9０-９]")
LATIN = re.compile(r"[A-Za-z]{2,}")
YEAR = re.compile(r"([0-9]{4})\s*年")
NUMBER = re.compile(r"[0-9]+")

# 稿子用空格分顿（「一句一行 空格断句」），TTS 会把空格吃掉，整段变成长串，
# 模型就开始跳读整句。把汉字之间的空格换成逗号，给模型明确的停顿边界。
CJK_SPACE = re.compile(r"(?<=[\u4e00-\u9fff])[ \t]+(?=[\u4e00-\u9fff])")


def normalize_spacing(text: str) -> tuple[str, int]:
    new, n = CJK_SPACE.subn("，", text)
    return new, n


# ---------------------------------------------------------------- 数字转中文

def num2cn(n: int) -> str:
    if n == 0:
        return "零"
    if n < 10:
        return CN_DIGITS[n]
    digits = str(n)
    out = ""
    length = len(digits)
    for i, d in enumerate(digits):
        v = int(d)
        pos = length - i - 1
        if v == 0:
            if out and not out.endswith("零"):
                out += "零"
        else:
            if pos >= len(CN_UNITS):
                return "".join(CN_DIGITS[int(c)] for c in digits)
            out += CN_DIGITS[v] + CN_UNITS[pos]
    out = out.rstrip("零")
    if out.startswith("一十"):
        out = out[1:]
    return out


def year2cn(year: str) -> str:
    return "".join(CN_DIGITS[int(c)] for c in year)


def fix_numbers(text: str, changes: list[dict]) -> str:
    def _year(m: re.Match) -> str:
        cn = year2cn(m.group(1))
        changes.append({"from": m.group(0), "to": f"{cn}年", "why": "年份逐位读"})
        return f"{cn}年"

    def _num(m: re.Match) -> str:
        raw = m.group(0)
        cn = num2cn(int(raw))
        changes.append({"from": raw, "to": cn, "why": "数字写中文"})
        return cn

    text = YEAR.sub(_year, text)
    return NUMBER.sub(_num, text)


# ---------------------------------------------------------------- 词库扫描

def load_lexicon(path: Path = LEXICON) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def find_word(text: str, word: str) -> list[dict]:
    """按行定位词条，返回 [{line, context}]。"""
    hits: list[dict] = []
    for idx, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or word not in line:
            continue
        start = line.find(word)
        left = max(0, start - 8)
        right = min(len(line), start + len(word) + 8)
        hits.append({"line": idx, "context": line[left:right]})
    return hits


def scan_lexicon(text: str, lexicon: dict) -> dict:
    groups = ("polyphone", "idiom", "rare", "names")
    out: dict[str, list] = {g: [] for g in groups}
    for group in groups:
        for entry in lexicon.get(group) or []:
            key = entry.get("word") or entry.get("char")
            if not key:
                continue
            hits = find_word(text, key)
            if not hits:
                continue
            item = {
                "word": key,
                "read": entry.get("read", ""),
                "note": entry.get("note", ""),
                "lines": [h["line"] for h in hits],
                "samples": [h["context"] for h in hits[:3]],
                "fix": entry.get("fix"),
            }
            out[group].append(item)
    return out


def apply_word_fixes(text: str, hits: dict, changes: list[dict]) -> str:
    for item in hits.get("polyphone", []) + hits.get("idiom", []):
        fix = item.get("fix")
        if not fix:
            continue
        before = text
        text = text.replace(item["word"], fix)
        if text != before:
            changes.append({
                "from": item["word"], "to": fix,
                "why": item.get("note", "") + "（读音锁定）",
            })
    return text


# ---------------------------------------------------------------- 硬项检查

def check_dots(text: str) -> list[dict]:
    rows: list[dict] = []
    for m in DOT.finditer(text):
        i = m.start()
        prev = text[i - 1] if i > 0 else ""
        nxt = text[i + 1] if i + 1 < len(text) else ""
        ok = bool(CJK.match(prev)) and bool(CJK.match(nxt))
        # 取上下文用于报告
        left = text[max(0, i - 10):i]
        right = text[i + 1:i + 11]
        rows.append({
            "context": (left + "·" + right).replace("\n", " "),
            "ok": ok,
            "spoken": "去点连读" if ok else "不会去点，会被拆开读",
        })
    return rows


def check_rare_chars(text: str) -> list[dict]:
    rows: list[dict] = []
    for idx, raw in enumerate(text.splitlines(), start=1):
        for ch in raw:
            if CJK_EXT.match(ch):
                rows.append({"char": ch, "line": idx, "context": raw.strip()[:30]})
    return rows


def check_latin(text: str, whitelist: list[str] | None = None) -> list[dict]:
    allow = set(whitelist or [])
    rows: list[dict] = []
    for idx, raw in enumerate(text.splitlines(), start=1):
        for m in LATIN.finditer(raw):
            token = m.group(0)
            if token.upper() in allow:
                continue
            rows.append({"token": token, "line": idx, "context": raw.strip()[:40]})
    return rows


def check_stop_runs(text: str, limit: int = 60) -> list[dict]:
    """一段里连续多少字没有句末标点：超过 limit 就是 TTS 没有停顿点。"""
    rows: list[dict] = []
    for idx, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        run = 0
        worst = 0
        for ch in line:
            if ch in "。！？!?":
                run = 0
            elif CJK.match(ch):
                run += 1
                worst = max(worst, run)
        if worst > limit:
            rows.append({"line": idx, "run": worst, "context": line[:40]})
    return rows


# ---------------------------------------------------------------- 报告

def render_md(payload: dict) -> str:
    rows = payload["items"]
    lines = [
        f"# 配音前读法门禁 · {payload['name']}",
        "",
        f"- 稿子：`{payload['text']}`",
        f"- 篇幅：{payload['chars']} 字",
        f"- 结论：**{payload['status']}**"
        + ("" if payload["status"] == "PASS" else "（配音已拦下，处理完再跑）"),
        f"- 硬项问题：{len(payload['blocking'])} / 自动改写：{len(payload['fixes'])} / "
        f"多音字 {len(rows['polyphone'])} · 成语 {len(rows['idiom'])} · "
        f"生僻字 {len(rows['rare'])} · 外国人名 {len(rows['names'])}",
        "",
    ]

    if payload["blocking"]:
        lines += ["## 0. 必须处理（硬项）", "", "| 类型 | 内容 | 段 | 说明 |", "|---|---|---|---|"]
        for b in payload["blocking"]:
            lines.append(f"| {b['kind']} | {b['token']} | {b.get('line', '-')} | {b['why']} |")
        lines.append("")

    lines += ["## 1. 已自动改写（数字 / 词库 fix → 朗读文本）", ""]
    hist = payload.get("fix_history") or payload["fixes"]
    if hist:
        lines += [f"本次改写 {len(payload['fixes'])} 处，累计 {len(hist)} 处。", "",
                  "| 原 | 改 | 原因 |", "|---|---|---|"]
        for f in hist:
            lines.append(f"| {f['from']} | {f['to']} | {f['why']} |")
    else:
        lines.append("无（稿子里没有阿拉伯数字，也没有触发词库 fix）")
    sp = payload.get("spacing") or {}
    if sp.get("converted"):
        lines.append(f"停顿规范化：本次把 {sp['converted']} 处汉字间空格改成逗号（TTS 读不到空格，长串会跳读）。")
    elif sp.get("leftover"):
        lines.append(f"停顿规范化：还有 {sp['leftover']} 处汉字间空格未转逗号。")
    else:
        lines.append("停顿规范化：汉字间空格已全部转成逗号。")
    lines.append("")

    lines += ["## 2. 外国人名连读", ""]
    if rows["names"]:
        lines += ["| 名字 | 朗读 | 段 | 处理 |", "|---|---|---|---|"]
        for n in rows["names"]:
            deal = ("稿子保留「·」用于显示，合成前自动去点连读"
                    if "·" in n["word"] else "无间隔号，按字连读")
            lines.append(
                f"| {n['word']} | {n['read']} | {','.join(map(str, n['lines']))} | {deal} |")
        lines.append("")
        if payload["dots"]:
            ok = sum(1 for d in payload["dots"] if d["ok"])
            lines.append(f"间隔号核查：{len(payload['dots'])} 处，可去点 {ok} 处"
                         + ("（全部夹在两个汉字之间，朗读连续）" if ok == len(payload["dots"])
                            else "，其余见硬项"))
        else:
            lines.append("间隔号核查：稿子里没有「·」，人名按字连读。")
    else:
        lines.append("无（稿子里没有外国人名）")
    lines.append("")

    lines += ["## 3. 多音字核对（读音表）", ""]
    if rows["polyphone"]:
        lines += ["| 词 | 正确读法 | 段 | 说明 | 处理 |", "|---|---|---|---|---|"]
        for p in rows["polyphone"]:
            deal = f"改写为「{p['fix']}」" if p["fix"] and p["fix"] != p["word"] else "保留（读法已核对，试听复核）"
            lines.append(
                f"| {p['word']} | {p['read']} | {','.join(map(str, p['lines']))} | {p['note']} | {deal} |")
    else:
        lines.append("无命中")
    lines.append("")

    lines += ["## 4. 成语 / 固定词组", ""]
    if rows["idiom"]:
        lines += ["| 词 | 正确读法 | 段 | 说明 |", "|---|---|---|---|"]
        for p in rows["idiom"]:
            lines.append(
                f"| {p['word']} | {p['read']} | {','.join(map(str, p['lines']))} | {p['note']} |")
    else:
        lines.append("无命中")
    lines.append("")

    lines += ["## 5. 生僻字", ""]
    if rows["rare"]:
        lines += ["| 字 | 读法 | 段 | 说明 |", "|---|---|---|---|"]
        for r in rows["rare"]:
            lines.append(
                f"| {r['word']} | {r['read']} | {','.join(map(str, r['lines']))} | {r['note']} |")
    else:
        lines.append("无命中")
    lines.append("")

    if payload["warnings"]:
        lines += ["## 6. 提示", ""]
        lines += [f"- {w}" for w in payload["warnings"]]
        lines.append("")

    lines += [
        "> 门禁口径：多音字只提示不改稿；只有「读音会被读错且改写不伤语义」的才在词库里配 fix。",
        "> 词库在 `references/pronounce_lexicon.json`，新踩的坑往对应分组加，改完重跑一次即可。",
    ]
    return "\n".join(lines) + "\n"


def run_gate(text_path: Path, out_dir: Path, fix: bool = True, name: str = "") -> dict:
    text = read_text_any(text_path)
    lexicon = load_lexicon()
    fixes: list[dict] = []

    if fix:
        text, space_fixes = normalize_spacing(text)
        text = fix_numbers(text, fixes)
        pre_hits = scan_lexicon(text, lexicon)
        text = apply_word_fixes(text, pre_hits, fixes)
        if fixes or space_fixes:
            write_text_utf8(text_path, text)
    else:
        space_fixes = 0

    hits = scan_lexicon(text, lexicon)
    dots = check_dots(text)
    blocking: list[dict] = []

    for idx, raw in enumerate(text.splitlines(), start=1):
        if DIGITS.search(raw):
            blocking.append({"kind": "阿拉伯数字", "token": raw.strip()[:30], "line": idx,
                             "why": "数字必须写中文，TTS 会按数字读或吞掉"})
        for m in LATIN.finditer(raw):
            blocking.append({"kind": "英文", "token": m.group(0), "line": idx,
                             "why": "英文缩写须写中文音读，或加进 preset speak_fixes"})

    for r in check_rare_chars(text):
        blocking.append({"kind": "字库外生僻字", "token": r["char"], "line": r["line"],
                         "why": "CJK 扩展区字符，TTS 字库可能没有，需换常用字或加 speak_fixes"})

    for d in dots:
        if not d["ok"]:
            blocking.append({"kind": "间隔号", "token": d["context"], "line": "-",
                             "why": "「·」不在两个汉字之间，strip_name_dots 去不掉，人名会被拆开读"})

    warnings: list[str] = []
    if not dots and hits["names"]:
        warnings.append("词库里有外国人名，但稿子里没出现「·」：确认不是写成空格或漏点。")
    leftover_spaces = len(CJK_SPACE.findall(text))
    if leftover_spaces:
        warnings.append(f"还有 {leftover_spaces} 处汉字之间的空格：TTS 会吞掉，长串容易跳读，建议 --fix 转逗号。")
    for r in check_stop_runs(text):
        warnings.append(f"第 {r['line']} 段有 {r['run']} 字没有句末标点，TTS 没有停顿点：{r['context']}")

    payload = {
        "name": name or text_path.parent.parent.name,
        "text": str(text_path),
        "chars": char_count(text),
        "checked_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "status": "FAIL" if blocking else "PASS",
        "fixes": fixes,
        "spacing": {"converted": space_fixes, "leftover": leftover_spaces},
        "dots": dots,
        "blocking": blocking,
        "warnings": warnings,
        "items": hits,
    }

    out_dir.mkdir(parents=True, exist_ok=True)

    # 改写记录累计保存：配音稿重生成后重跑不丢审计痕迹
    log_path = out_dir / "pronounce_fixes.json"
    history: list[dict] = []
    if log_path.exists():
        try:
            history = json.loads(log_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            history = []
    for f in fixes:
        if not any(h.get("from") == f["from"] and h.get("to") == f["to"] for h in history):
            f = dict(f, first_seen=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            history.append(f)
    if history:
        write_json(log_path, history)

    payload["fix_history"] = history

    write_json(out_dir / "pronounce_gate.json", payload)
    write_text_utf8(out_dir / "pronounce_gate.md", render_md(payload))
    return payload


def summary(payload: dict) -> str:
    rows = payload["items"]
    return (
        f"读法门禁 {payload['status']}：硬项 {len(payload['blocking'])} / 改写 {len(payload['fixes'])} / "
        f"多音字 {len(rows['polyphone'])} · 成语 {len(rows['idiom'])} · "
        f"生僻字 {len(rows['rare'])} · 人名 {len(rows['names'])}"
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="配音前读法门禁")
    ap.add_argument("--work", help="片目录（默认核对 <work>/build/配音稿.txt）")
    ap.add_argument("--text", help="显式指定稿子；默认 <work>/build/配音稿.txt")
    ap.add_argument("--out-dir", help="报告目录，默认 <work>/build")
    ap.add_argument("--name", default="")
    ap.add_argument("--fix", dest="fix", action="store_true", default=True,
                    help="自动改写阿拉伯数字与带 fix 的词条（默认开）")
    ap.add_argument("--no-fix", dest="fix", action="store_false")
    args = ap.parse_args(argv)

    work = Path(args.work).resolve() if args.work else None
    text = Path(args.text) if args.text else (build_dir(work) / "配音稿.txt" if work else None)
    if not text or not text.exists():
        raise SystemExit(f"找不到配音稿 {text}：先跑 alan_edit.py script")

    out_dir = Path(args.out_dir) if args.out_dir else (build_dir(work) if work else text.parent)
    payload = run_gate(text, out_dir, fix=args.fix, name=args.name or (work.name if work else ""))
    print(summary(payload))
    print(f"  核对表 : {out_dir / 'pronounce_gate.md'}")
    if payload["blocking"]:
        print("  [FAIL] 硬项未清，配音步骤会拦下：")
        for b in payload["blocking"][:8]:
            print(f"    - {b['kind']}：{b['token']}（{b['why']}）")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
