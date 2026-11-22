# -*- coding: utf-8 -*-
"""生成定妆与场景锚点审核清单（给人审，不调 GPU）。"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    cast = json.loads((ROOT / "refs" / "cast_spec.json").read_text(encoding="utf-8"))
    sc = json.loads((ROOT / "refs" / "scene_spec.json").read_text(encoding="utf-8"))

    L = ["# 09 片头第一大段 · 定妆与场景锚点清单", "",
         "> 全片通用（8 主角 + 小恶魔 + 3 张匿名群像 = 12 张定妆；6 个场景锚点）。"
         "审核通过后一次性出图，后续所有关键帧都以这些图为 `image_1` 编辑派生。", "",
         "## 出图参数", "- 1536×864 / 26 步 / cfg 1.5 / shift 3.1 / euler+simple / 每张 2 候选",
         f"- 风格后缀：`{cast['style_suffix']}`", "",
         "## 一、定妆（12 张）", "", "| ID | 角色 | 定位 | 识别点（防漂） |", "|---|---|---|---|"]
    for c in cast["chars"]:
        L.append(f"| `{c['id']}` | {c['name']} | {c['role']} | {c['look'][-26:]} |")

    L += ["", "> 每张都是半身、四分之三侧、中性灰背景，保证编辑时脸不漂。", "",
          "## 二、场景锚点（6 张，全部无人物）", "", "| ID | 场景 | 用于 |", "|---|---|---|"]
    for s in sc["scenes"]:
        L.append(f"| `{s['id']}` | {s['name']} | {', '.join(s['used_by'])} |")

    L += ["", "## 三、逐条 prompt（审这 12 个人 + 6 个景）", "", "### 定妆"]
    for c in cast["chars"]:
        L += [f"**{c['name']}**（`{c['id']}`）", f"> {c['prompt']}；{cast['style_suffix']}", ""]
    L += ["### 场景锚点"]
    for s in sc["scenes"]:
        L += [f"**{s['name']}**（`{s['id']}`）", f"> {s['prompt']}；{sc['style_suffix']}", ""]

    L += ["## 四、审核点（红线）", "",
          "1. **不能像任何真实演员**（三大尖叫女王一律不复刻）；像了就退回重出。",
          "2. 年代感必须是 1988：大头发、垫肩、亮色防风衣、CRT、霓虹，不能出现现代物。",
          "3. 脸要能复用：同一角色换机位/换景后仍认得出是同一人（靠识别点）。",
          "4. 手部：定妆阶段只要出现畸形手就重出，不要留到后面。",
          "5. 中文文字（频道卡/片名卡）不在本轮出，第 3 阶段单独出并人工逐字核对。"]

    out = ROOT / "projects" / "09_片头第一大段" / "定妆与锚点清单.md"
    out.write_text("\n".join(L), encoding="utf-8")
    print(f"OK -> {out}")


if __name__ == "__main__":
    main()
