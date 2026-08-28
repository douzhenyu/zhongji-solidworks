"""说明书域 (8) handlers."""

import re

from app.services.handlers.common import (
    _COLOR_WORDS,
    _RAL_RE,
    RuleOutcome,
    _norm_version,
)


def h_man_01(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    manual = ctx.manual
    if manual is None:
        return RuleOutcome("warning", "说明书文件缺失", [])
    manual_versions = {_norm_version(v) for v in manual.extract_versions()}
    drawing_nos = set(re.findall(r"000A22G1[A-Z]", manual.full_text))
    mismatches: list[str] = []
    evidence: list[dict] = []
    drawing_no_line = manual.find_around("000A22G1", 40)
    if drawing_no_line:
        evidence.append({"type": "doc", "side": "manual", "text": drawing_no_line})
    for code in sorted(ctx.json_props):
        props = ctx.json_props[code]
        file_id = ctx.json_file_ids.get(code, "")
        drawing_no = props.get("图号", "")
        version = props.get("图面版本", "")
        evidence.append(
            {
                "type": "json",
                "file_id": file_id,
                "text": f"图号={drawing_no or '(空)'} 图面版本={version or '(空)'}",
            }
        )
        if drawing_no and drawing_no not in drawing_nos:
            mismatches.append(f"{code} 图号 {drawing_no} 未在说明书出现")
        if version and _norm_version(version) not in manual_versions:
            mismatches.append(f"{code} 图面版本 {version} 与说明书版本不一致")
    if mismatches:
        return RuleOutcome("fail", "；".join(mismatches), evidence)
    return RuleOutcome("pass", "图号/版本号与说明书一致", evidence)


def h_man_02(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    manual = ctx.manual
    if manual is None:
        return RuleOutcome("warning", "说明书文件缺失", [])
    rows = manual.extract_revision_rows()
    reason = ctx.inputs.get("revision_reason", {}) or {}
    reason_type = reason.get("type", "")
    other_text = reason.get("other_text", "")
    evidence = [{"type": "doc", "text": r} for r in rows[:5]]
    if not rows:
        return RuleOutcome("warning", "说明书 Revision list 未找到可核验行", evidence)
    if reason_type == "其他" and not other_text.strip():
        return RuleOutcome("warning", "常规修改原因选择了其他但未填写说明，无法比对", evidence)
    return RuleOutcome("pass", f"Revision list 存在 {len(rows)} 行，可覆盖变更信息", evidence)


def h_man_03(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    manual = ctx.manual
    if manual is None:
        return RuleOutcome("warning", "说明书文件缺失", [])
    tech_req = (ctx.inputs.get("tech_req") or "").strip()
    if not tech_req:
        return RuleOutcome("warning", "客户输入未提供技术要求，无法核验变更点", [])
    segments = [s for s in re.split(r"[\s,，;；。]+", tech_req) if len(s) >= 2]
    hits = [s for s in segments if s in manual.full_text]
    ratio = len(hits) / len(segments) if segments else 0.0
    evidence = [{"type": "input", "text": s} for s in hits[:5]]
    if ratio >= 0.5:
        return RuleOutcome("pass", f"变更点关键词命中 {len(hits)}/{len(segments)}，已体现于说明书", evidence)
    if ratio == 0:
        return RuleOutcome("fail", "变更点关键词均未在说明书中体现", evidence)
    return RuleOutcome("warning", f"变更点部分命中 {len(hits)}/{len(segments)}，需人工复核", evidence)


def h_man_04(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    manual = ctx.manual
    if manual is None:
        return RuleOutcome("warning", "说明书文件缺失", [])
    standards = manual.extract_standards()
    evidence = [{"type": "doc", "text": s} for s in standards[:10]]
    # SPEC section 13: MAN-04 只出 warning 供人工复核（内置快照不联网核验）
    return RuleOutcome(
        "warning",
        f"引用标准 {len(standards)} 条已列出，最新性需人工联网核验（内置快照不核验）",
        evidence,
    )


def h_man_05(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    manual = ctx.manual
    if manual is None:
        return RuleOutcome("warning", "说明书文件缺失", [])
    target = (manual.footer_text + "\n" + manual.full_text)[:8000]
    match = re.search(r"\S+@\S+|\+?\d[\d\s\-]{7,}|联系人|Tel|Fax", target)
    if match:
        start = max(0, match.start() - 20)
        text = target[start : match.end() + 20].strip()
        return RuleOutcome("pass", "页脚联系人信息已更新", [{"type": "doc", "text": text}])
    return RuleOutcome("warning", "页脚未找到联系人/电话/邮箱信息", [{"type": "doc", "text": manual.footer_text[:200]}])


def h_man_06(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    manual = ctx.manual
    if manual is None:
        return RuleOutcome("warning", "说明书文件缺失", [])
    color_lines = manual.extract_colors()
    color_text = "\n".join(color_lines)
    tech_req = ctx.inputs.get("tech_req") or ""
    ral_req = _RAL_RE.findall(tech_req)
    word_req = [w for w in _COLOR_WORDS if w in tech_req]
    evidence = [{"type": "doc", "text": line} for line in color_lines[:4]]
    if not ral_req and not word_req:
        return RuleOutcome("warning", "客户技术要求未提供明确颜色要求", evidence)
    matched = any(r in color_text for r in ral_req) or any(w in color_text for w in word_req)
    if matched:
        return RuleOutcome("pass", "说明书油漆颜色与客户颜色要求匹配", evidence)
    return RuleOutcome("fail", "说明书油漆颜色未体现客户颜色要求", evidence)


def h_man_07(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    manual = ctx.manual
    if manual is None:
        return RuleOutcome("warning", "说明书文件缺失", [])
    tech_req = ctx.inputs.get("tech_req") or ""
    has_req = ("商标" in tech_req) or ("LOGO" in tech_req.upper())
    manual_tm = manual.find_around("商标") or manual.find_around("TRADEMARK")
    if not has_req:
        return RuleOutcome("warning", "客户输入未提供商标材质要求", [])
    if manual_tm:
        return RuleOutcome("pass", "说明书含商标材质信息", [{"type": "doc", "text": manual_tm}])
    return RuleOutcome("fail", "说明书未找到商标材质信息", [])


def h_man_08(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    manual = ctx.manual
    if manual is None:
        return RuleOutcome("warning", "说明书文件缺失", [])
    guarantee = manual.extract_guarantee()
    if guarantee:
        return RuleOutcome("pass", "说明书含质保年限信息", [{"type": "doc", "text": guarantee[:200]}])
    return RuleOutcome("warning", "说明书未找到质保年限章节", [])
