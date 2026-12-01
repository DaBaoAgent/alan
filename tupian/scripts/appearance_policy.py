# -*- coding: utf-8 -*-
"""Alan 出片外观规则 2026-11-26 v2（全局默认）。

- 女主/女配：前凸后翘、腰细胯圆、S-curve、身材傲人，胸围必须雄伟。
- 领口：允许露出一点浅乳沟；胸仍必须被衣服完全包住，不露胸、不露乳头、
  不露内衣、不深 V。
- 美女（女主/女配出镜）关键帧占比 >= 60%。

新片默认套用本策略。cast_spec.json 里写 "appearance_policy": "legacy" 的片
（19《蝎尾案》正在制作，按大宝 2026-11-26 口头豁免）跳过外观审计与比例门禁。
细则见 docs/定妆规范-2026-11-26.md。
"""
from __future__ import annotations

import re

POLICY_ID = "beauty-2026-12-01"
LEGACY = "legacy"
MIN_BEAUTY_RATIO = 0.60

# 新片全局 style_suffix 的女性身材/领口基准措辞（可直接拼进角色 prompt 或 style_suffix）
# 2026-12-01 定稿：实拍胶片剧照画风 + 上围再推两档 + 只露肩不露乳沟
FEMALE_BODY = (
    "shot as a real 35mm film still, photorealistic, visible skin texture, "
    "voluptuous hourglass figure with a very full, high-set bust visibly filling the fabric, "
    "an extreme S-curve, cinched waist and rounded hips, fitted period wardrobe following the body"
)
CLEAVAGE_LINE = (
    "a straight one-line neckline sitting over the collarbones, the chest fully covered with no "
    "cleavage, only the shoulders and the upper edge of the collarbones bare"
)
# 新片 negative 里仍然不要出现的词（beauty_ratio 会把含 cleavage 的 negative 记为 neg_bad）
NEG_DROP = ("cleavage", "low-cut neckline", "low-cut top", "revealing outfit")
# 防露胸底线，negative 必须保留
NEG_KEEP = ("exposed breasts", "nudity")

_FEMALE_CHAR_RE = re.compile(r"\b(woman|women|girl|lady|female|blonde|brunette|redhead)\b", re.I)
_MALE_CHAR_RE = re.compile(r"\b(man|men|boy|male|he|his)\b", re.I)

_ZH_BEAUTY = re.compile(
    r"她|姑娘|女人|女子|女郎|女士|美女|少女|女孩|裙|旗袍|乳沟|胸|浴巾|内衣|比基尼|"
    r"高跟鞋|长发|金发|红发|卷发|口红|丝袜"
)
_EN_BEAUTY = re.compile(
    r"\b(woman|women|girl|girls|lady|ladies|female|she|her|hers|blonde|brunette|redhead|"
    r"waitress|nurse|maid|dress|dresses|skirt|blouse|camisole|gown|cleavage|bust|bra|"
    r"bikini|nightgown|lingerie|high heels?)\b",
    re.I,
)


def policy_of(cast: dict) -> str:
    return str(cast.get("appearance_policy") or POLICY_ID).strip().lower()


def char_gender(c: dict) -> str:
    """female / male / unknown。优先显式 gender，其次从定妆 prompt 判断。"""
    g = str(c.get("gender") or "").strip().lower()
    if g:
        return "female" if g.startswith("f") else "male" if g.startswith("m") else "unknown"
    if c.get("female") is True:
        return "female"
    text = " ".join(str(c.get(k) or "") for k in ("prompt", "style_suffix"))
    head = text[:160]
    if _FEMALE_CHAR_RE.search(head):
        return "female"
    if _MALE_CHAR_RE.search(head):
        return "male"
    return "female" if _FEMALE_CHAR_RE.search(text) else "unknown"


def female_ids(cast: dict) -> set:
    return {c["id"] for c in cast.get("chars", []) if char_gender(c) == "female"}


def name_map(cast: dict) -> dict:
    m = {}
    for c in cast.get("chars", []):
        m[c["id"]] = c["id"]
        for k in ("name", "alias", "cn"):
            if c.get(k):
                m[str(c[k])] = c["id"]
        for a in c.get("aliases") or []:
            m[str(a)] = c["id"]
    return m


def is_beauty_shot(shot: dict, female: set, nmap: dict) -> bool:
    """这一镜（关键帧）画面里有没有美女出镜。shot["beauty"] 显式标记优先。"""
    flag = shot.get("beauty")
    if isinstance(flag, bool):
        return flag
    for name in shot.get("cast") or []:
        cid = nmap.get(str(name), str(name))
        if cid in female:
            return True
    text = " ".join(str(shot.get(k) or "") for k in ("visual", "prompt"))
    return bool(_ZH_BEAUTY.search(text) or _EN_BEAUTY.search(text))


def effective_negative(cast: dict, c: dict) -> str:
    if c.get("negative_override"):
        return str(c["negative_override"])
    neg = str(cast.get("negative") or "")
    if c.get("negative"):
        neg += ", " + str(c["negative"])
    return neg


def audit_cast(cast: dict) -> tuple[str, list[str], list[str]]:
    """审 cast_spec。返回 (policy, hard, warn)；legacy 片直接通过。"""
    pol = policy_of(cast)
    if pol == LEGACY:
        return pol, [], []
    hard, warn = [], []
    for c in cast.get("chars", []):
        if char_gender(c) != "female":
            continue
        cid = c.get("id")
        strict = str(c.get("neckline") or "").strip().lower() == "strict"
        neg = effective_negative(cast, c).lower()
        if not strict and "cleavage" in neg:
            hard.append(
                f'{cid}: negative 仍含 cleavage（beauty_ratio 会记为 neg_bad；'
                f'不露沟靠正向领口措辞实现，不要往 negative 里写 cleavage）'
            )
        for w in NEG_KEEP:
            if w not in neg:
                hard.append(f'{cid}: negative 缺 "{w}"（防露胸底线不能丢）')
        text = (
            " ".join(str(c.get(k) or "") for k in ("prompt", "style_suffix"))
            + " "
            + str(cast.get("style_suffix") or "")
        ).lower()
        if not any(k in text for k in ("bust", "full-figured", "ample chest")):
            warn.append(f"{cid}: 没写胸围饱满措辞（bust / full-figured）")
    suffix = str(cast.get("style_suffix") or "").lower()
    if "small modest amount of cleavage" in suffix or "showing a small modest" in suffix:
        hard.append(
            "film style_suffix 仍是旧『浅V微露乳沟』模板；2026-12-01 定稿改为只露肩不露沟，"
            "请换 docs/出图标准定稿-2026-12-01.md 的模板"
        )
    return pol, hard, warn
