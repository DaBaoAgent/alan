# -*- coding: utf-8 -*-
"""口播稿 → build/配音稿.txt + build/segments.json（句子级）。

用法：python scripts/prep_script.py --work "D:\\@kaifa\\Alan\\films\\<片名>"
"""
import argparse, json, re
from pathlib import Path

PUNCT = r"[，。！？、：:；；“”\"'·…\-\s]"


def plain(s: str) -> str:
    return re.sub(PUNCT, "", s)


def sentences(text: str):
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        for p in re.split(r"(?<=[。！？])", line):
            p = p.strip()
            if plain(p):
                out.append(p)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    a = ap.parse_args()
    work = Path(a.work)
    src = work / "口播稿_定稿.txt"
    if not src.exists():
        raise SystemExit(f"缺口播稿：{src}")
    raw = src.read_text(encoding="utf-8")

    # 汉字之间多余空格去掉；保留原有标点与换行结构
    cleaned = re.sub(r"(?<=[\u4e00-\u9fa5，。！？、；：])\s+(?=[\u4e00-\u9fa5])", "", raw)
    cleaned = re.sub(r"[ \t]+", " ", cleaned).strip() + "\n"

    build = work / "build"
    build.mkdir(parents=True, exist_ok=True)
    (build / "配音稿.txt").write_text(cleaned, encoding="utf-8")

    sents = sentences(cleaned)
    data = {
        "film": work.name,
        "count": len(sents),
        "chars": sum(len(plain(s)) for s in sents),
        "segments": [{"index": i + 1, "text": s, "chars": len(plain(s))} for i, s in enumerate(sents)],
    }
    (build / "segments.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"配音稿 -> {build / '配音稿.txt'}")
    print(f"{len(sents)} 句 / {data['chars']} 字 -> {build / 'segments.json'}")


if __name__ == "__main__":
    main()
