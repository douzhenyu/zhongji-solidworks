"""VLM prompt templates, keyed by rules_40.json params.prompt_id.

Every prompt forces a strict JSON schema output (SPEC section 11 pit 4):
  {"verdict": "pass|fail|warning", "confidence": 0-1,
   "evidence": [{"page": 1-based, "rect": {"x","y","w","h"} or null, "text": "原文"}],
   "conclusion": "一句话结论"}
{rule_title} and {doc_anchor} placeholders are injected by the rule engine.
"""

from __future__ import annotations

import json

_JSON_SCHEMA = """请严格按以下 JSON 结构输出（不要输出 JSON 之外任何文字）：
{
  "verdict": "pass" 或 "fail" 或 "warning",
  "confidence": 0.0 到 1.0 的小数,
  "evidence": [{"page": 页码(整数, 1 起), "rect": {"x": 0, "y": 0, "w": 0, "h": 0} 或 null, "text": "图面证据原文(必填,尽量完整)"}],
  "conclusion": "一句话判定结论(中文)"
}
"""

_BASE = "你是资深集装箱审图工程师。请审阅附带的所有工程图纸页面。判定规则：{rule_title}。\n"


def _tpl(instruction: str) -> str:
    return _BASE + instruction + "\n" + _JSON_SCHEMA


TEMPLATES: dict[str, str] = {
    "door_sealant_color": _tpl(
        "检查门端图密封胶颜色是否与外面漆颜色相符。外面漆颜色基准：{doc_anchor}（如无基准值请说明）。"
    ),
    "door_hinge_sealant_note": _tpl(
        "检查门铰链区域的打胶注释是否指向正确位置（注释引线应对准铰链/焊缝特征）。"
    ),
    "weld_symbol_offset": _tpl("检查焊接符号是否相对其指向的焊缝特征位置发生偏移。"),
    "vent_sealant_marked": _tpl("检查侧板通风器区域是否标注了打胶（sealant）注释。"),
    "vent_rivet_sealant_marked": _tpl("检查通风器铆钉是否标注打胶注释。"),
    "front_beam_weld_direction": _tpl(
        "检查 40HC 前端下梁是否标注了焊缝朝向。21A 数据集按图纸实际内容判定标注存在性与正确性。"
    ),
    "floor_support_sealant_note": _tpl(
        "检查塑料地板支撑是否有打胶注释，焊接区域是否有多余注释。"
    ),
    "gooseneck_sponge_needed": _tpl(
        "检查鹅颈槽地板角钢区域结构，判断该处是否需要配置海绵条，并检查是否已配置。"
    ),
    "roof_one_piece_formed": _tpl("核实顶板图是否为一次成型顶板图（标题栏/图纸内容判定）。"),
    "tm_four_views_vs_ga": _tpl(
        "附带的图片按顺序：第 1 张为商标图，第 2 张为总图（000A22G1G 总装配）。"
        "请对比商标图四个视图与总图中门板波形形状、通风器数量与排布是否一致。"
        "evidence 中的 page 填写对应图片的序号（第几张图片，从 1 起）。"
    ),
    "tm_marking_color": _tpl(
        "检查商标图 ISO 标、重量标颜色是否与外面漆颜色匹配。外面漆颜色基准：{doc_anchor}（如无基准值请说明）。"
    ),
    "tm_customer_logo": _tpl(
        "重点检查客户 LOGO 是否与客户技术文件/信息要求一致。客户要求基准：{doc_anchor}（如无基准值请说明）。"
    ),
    "tm_weight_plate_value": _tpl(
        "附带的图片按顺序：第 1 张为商标图，第 2 张为总图（000A22G1G 总装配）。"
        "重点核对重量标数值与说明书、总图是否一致，格式是否正确，同时对照总图中的重量标注。"
        "基准值：{doc_anchor}（如无基准值请说明）。"
        "evidence 中的 page 填写对应图片的序号（第几张图片，从 1 起）。"
    ),
    "tm_nameplate_customer": _tpl(
        "重点检查铭牌上客户公司名称和地址是否准确、完整。客户信息基准：{doc_anchor}（如无基准值请说明）。"
    ),
    "tm_nameplate_test_values": _tpl(
        "重点检查铭牌上试验数值是否准确。说明书试验数值基准：{doc_anchor}（如无基准值请说明）。"
    ),
    "gen_sheet_metal_thickness": _tpl(
        "检查各视图钣金件厚度标注的完整性。spatial 抽取的厚度集合（应覆盖）：{doc_anchor}，请核对图面标注覆盖。"
    ),
    "gen_sealant_notes": _tpl("检查总装配图面打胶注释的完整性（是否有应标注而未标注的打胶部位）。"),
    "gen_weld_notes": _tpl("检查总装配图面焊接符号/注释的完整性。"),
}


def build_prompt(prompt_id: str, rule_title: str, doc_anchor: str = "") -> str:
    template = TEMPLATES.get(prompt_id)
    if template is None:
        template = _tpl("请按图纸实际内容进行审图判定。")
    return (
        template.replace("{rule_title}", rule_title)
        .replace("{doc_anchor}", doc_anchor or "未提供")
    )


def extract_json_payload(text: str) -> dict:
    """Parse model output; tolerate markdown fences and trailing prose."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("model output contains no JSON object")
    return json.loads(cleaned[start : end + 1])
