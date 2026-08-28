"""总图/门端图/侧板图/前端图/底架图 handlers."""

from app.services.doc_parser import pdf_keyword_context
from app.services.handlers.common import (
    _MM_RE,
    _NUM_RE,
    RuleOutcome,
    _find_comps,
    _thickness_set,
    _translation,
)

# 总图域 (5)
# ---------------------------------------------------------------------------


def h_tot_01(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    manual = ctx.manual
    if manual is None:
        return RuleOutcome("warning", "说明书文件缺失", [])
    dims = manual.extract_dimensions()
    reference = rule.params.get("reference", {})
    tol = float(rule.params.get("tolerance_mm", 6))
    evidence = [{"type": "doc", "text": v} for v in dims.values()]
    g_file = ctx.json_file_ids.get("000A22G1G", "")
    volume = (ctx.json_props.get("000A22G1G", {}) or {}).get("体积", "")
    if volume:
        evidence.append({"type": "json", "file_id": g_file, "text": f"体积={volume}"})
    if not dims:
        return RuleOutcome("warning", "说明书尺寸取值未提取到", evidence)
    mismatches: list[str] = []
    for key, ref_val in reference.items():
        ref_num = float(str(ref_val).replace(",", "").replace(" cu.m", "").split()[0])
        line = dims.get(key, "")
        if not line:
            continue
        found = _NUM_RE.findall(line)
        if not found:
            continue
        actual = float(found[0].replace(",", ""))
        if abs(actual - ref_num) > tol:
            mismatches.append(f"{key} 实测 {actual} vs 基准 {ref_num}")
    if mismatches:
        return RuleOutcome("fail", "；".join(mismatches), evidence)
    return RuleOutcome("pass", "总图尺寸/容积与说明书基准一致（容差 6mm）", evidence)


def h_tot_02(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    manual = ctx.manual
    if manual is None:
        return RuleOutcome("warning", "说明书文件缺失", [])
    ratings = manual.extract_ratings()
    evidence = [{"type": "doc", "text": f"ratings: {ratings}"}]
    g_file = ctx.json_file_ids.get("000A22G1G", "")
    tare = (ctx.json_props.get("000A22G1G", {}) or {}).get("净重", "")
    if tare:
        evidence.append({"type": "json", "file_id": g_file, "text": f"净重={tare}"})
    reference = rule.params.get("reference", {})
    tol_pct = float(rule.params.get("tolerance_pct", 2))
    mismatches: list[str] = []
    for key, ref_val in reference.items():
        if key in ("tare_weight_kg", "max_gross_kg") and key not in ratings:
            continue
        actual = ratings.get(key)
        ref_num = float(ref_val)
        if actual is None:
            continue
        if abs(actual - ref_num) / ref_num * 100 > tol_pct:
            mismatches.append(f"{key} 实测 {actual} vs 基准 {ref_num}kg")
    if mismatches:
        return RuleOutcome("fail", "；".join(mismatches), evidence)
    if not ratings:
        return RuleOutcome("warning", "说明书净重/总重数值未提取到", evidence)
    return RuleOutcome("pass", "净重/堆码/地板强度数值与说明书基准一致（容差 2%）", evidence)


def h_tot_03(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    counts: dict[str, int] = {}
    for code in ("000A22G1G", "000A22G1S", "000A22G1B"):
        for kw in ("锁杆", "通风器", "地板钉"):
            n = len(_find_comps(ctx, code, kw))
            counts[f"{code}:{kw}"] = n
    evidence = [{"type": "json", "text": f"spatial 计数 {counts}"}]
    total = sum(counts.values())
    if total == 0:
        return RuleOutcome("warning", "锁杆/通风器/地板钉 在 spatial 中均未找到", evidence)
    return RuleOutcome("pass", f"spatial 计数合计 {total}，排布数据可用", evidence)


def h_tot_04(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    tech_req = ctx.inputs.get("tech_req") or ""
    req_thickness = [float(m) for m in _MM_RE.findall(tech_req)]
    g_comps = _find_comps(ctx, "000A22G1G", "板", "梁")
    thickness_set = _thickness_set(g_comps)
    evidence: list[dict] = []
    if req_thickness:
        evidence.append({"type": "input", "text": f"客户要求板厚 {req_thickness}mm"})
    if thickness_set:
        evidence.append({"type": "json", "text": f"spatial G 钣金厚度集合 {sorted(thickness_set)}"})
    g_file = ctx.json_file_ids.get("000A22G1G", "")
    prop_thickness = (ctx.json_props.get("000A22G1G", {}) or {}).get("厚度", "")
    if prop_thickness:
        evidence.append({"type": "json", "file_id": g_file, "text": f"厚度={prop_thickness}"})
    if not req_thickness:
        return RuleOutcome("warning", "客户技术要求未提供板厚数值", evidence)
    missing = [t for t in req_thickness if not any(abs(t - s) < 0.01 for s in thickness_set)]
    if not missing:
        return RuleOutcome("pass", f"客户要求板厚 {req_thickness}mm 已体现在总图", evidence)
    return RuleOutcome("fail", f"客户要求板厚 {missing}mm 未在总图钣金厚度集合中体现", evidence)


def h_tot_05(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    comps = _find_comps(ctx, "000A22G1G", "拉筋", "绳环")
    if not comps:
        return RuleOutcome("warning", "总图未找到拉筋/绳环组件", [])
    materials = sorted({c.get("material_name", "") for c in comps if c.get("material_name")})
    thickness = sorted(_thickness_set(comps))
    xs = [_translation(c)[0] for c in comps]
    xs = [x for x in xs if x is not None]
    symmetric = True
    if xs:
        mean = sum(xs) / len(xs)
        spread = max(xs) - min(xs)
        symmetric = spread > 0 and all(abs(x - mean) < spread * 0.55 for x in xs)
    evidence = [
        {
            "type": "json",
            "text": f"拉筋/绳环 {len(comps)} 项；材质 {materials}；厚度 {thickness}；对称性 {symmetric}",
        }
    ]
    return RuleOutcome("pass", f"拉筋/绳环 {len(comps)} 项，排布数据可用", evidence)


# ---------------------------------------------------------------------------
# 门端图 (3) / 侧板图 (1) / 前端图 (2) / 底架图 (3)
# ---------------------------------------------------------------------------


def h_door_01(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    comps = _find_comps(ctx, "000A22G1E", "铰链", "门绳", "铆钉")
    if not comps:
        return RuleOutcome("warning", "门端图未找到铰链/门绳/铆钉组件", [])
    materials = sorted({c.get("material_name", "") for c in comps if c.get("material_name")})
    return RuleOutcome("pass", f"铰链/门绳/铆钉 {len(comps)} 项；材质 {materials}", [
        {"type": "json", "text": f"materials={materials}"}
    ])


def h_door_02(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    comps = _find_comps(ctx, "000A22G1E", "门封", "压条", "胶条")
    if not comps:
        return RuleOutcome("warning", "门端图未找到门封/压条/胶条组件", [])
    has_abs = any("ABS" in (c.get("material_name", "") or "").upper() for c in comps)
    materials = sorted({c.get("material_name", "") for c in comps if c.get("material_name")})
    evidence = [{"type": "json", "text": f"materials={materials}"}]
    if has_abs:
        return RuleOutcome("pass", "门封压条材质命中 ABS", evidence)
    return RuleOutcome("fail", "门封/压条组件存在但材质未命中 ABS", evidence)


def h_door_06(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    lock = _find_comps(ctx, "000A22G1E", "锁杆")
    brace = _find_comps(ctx, "000A22G1E", "后角柱拉筋")
    evidence: list[dict] = []
    if lock:
        leaves = sum(1 for c in lock if c.get("leaf"))
        evidence.append({"type": "json", "text": f"锁杆组件 {len(lock)} 项，其中 leaf {leaves} 项（判定整套/散件）"})
    if brace:
        evidence.append({"type": "json", "text": f"后角柱拉筋 {len(brace)} 项"})
    if lock and brace:
        return RuleOutcome("pass", "锁杆结构与后角柱拉筋排布数据可用", evidence)
    return RuleOutcome("warning", "锁杆或后角柱拉筋数据缺失", evidence)


def h_side_03(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    s = _find_comps(ctx, "000A22G1S", "顶侧梁", "绳环", "通风器")
    g = _find_comps(ctx, "000A22G1G", "绳环", "通风器")
    evidence = [
        {"type": "json", "text": f"侧板图 {len(s)} 项；总图 {len(g)} 项"},
    ]
    if s and g:
        return RuleOutcome("pass", f"侧板图与总图绳环/通风器数量均可用（侧板 {len(s)} / 总图 {len(g)}）", evidence)
    return RuleOutcome("warning", "侧板图或总图相关组件缺失，无法比对", evidence)


def h_front_01(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    comps = _find_comps(ctx, "000A22G1F", "三角板", "鹅颈槽封板")
    if not comps:
        return RuleOutcome("warning", "前端图未找到三角板/鹅颈槽封板组件", [])
    thickness = sorted(_thickness_set(comps))
    return RuleOutcome("pass", f"三角板/鹅颈槽封板 {len(comps)} 项；板厚 {thickness}", [
        {"type": "json", "text": f"thickness={thickness}"}
    ])


def h_front_02(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    comps = _find_comps(ctx, "000A22G1F", "前角柱拉筋")
    if not comps:
        return RuleOutcome("warning", "前端图未找到前角柱拉筋组件", [])
    materials = sorted({c.get("material_name", "") for c in comps if c.get("material_name")})
    thickness = sorted(_thickness_set(comps))
    return RuleOutcome("pass", f"前角柱拉筋 {len(comps)} 项；材质 {materials}；板厚 {thickness}", [
        {"type": "json", "text": f"materials={materials}, thickness={thickness}"}
    ])


def h_chas_01(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    manual = ctx.manual
    if manual is None:
        return RuleOutcome("warning", "说明书文件缺失", [])
    manual_line = manual.find_around("下沉") or manual.find_around("地板钉")
    manual_depth: float | None = None
    evidence: list[dict] = []
    if manual_line:
        match = _MM_RE.search(manual_line)
        if match:
            manual_depth = float(match.group(1))
            evidence.append({"type": "doc", "text": manual_line})
    pdf_texts = ctx.get_pdf_texts("000A22G1B")
    contexts = pdf_keyword_context(pdf_texts, ["下沉", "深度", "沉头"])
    pdf_depths: list[float] = []
    for item in contexts[:5]:
        evidence.append({"type": "pdf", "file_id": ctx.pdf_file_ids.get("000A22G1B", ""), "page": item["page"], "text": item["text"]})
        match = _MM_RE.search(item["text"])
        if match:
            pdf_depths.append(float(match.group(1)))
    if manual_depth is None or not pdf_depths:
        return RuleOutcome("warning", "说明书或底架图未提取到地板钉下沉深度", evidence)
    tol = float(rule.params.get("tolerance_mm", 0.5))
    ok = any(abs(manual_depth - d) <= tol for d in pdf_depths)
    if ok:
        return RuleOutcome("pass", f"地板钉下沉深度 说明书 {manual_depth}mm 与图面一致", evidence)
    return RuleOutcome("fail", f"地板钉下沉深度 说明书 {manual_depth}mm 与图面 {pdf_depths} 不一致", evidence)


def h_chas_03(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    comps = _find_comps(ctx, "000A22G1B", "横梁")
    if not comps:
        return RuleOutcome("warning", "底架图未找到横梁组件", [])
    thickness = sorted(_thickness_set(comps))
    ref = rule.params.get("reference", {})
    ref_thickness = float(str(ref.get("small_crossmember", "4.0")).split(" x ")[-1].replace(" mm", ""))
    has_ref = any(abs(t - ref_thickness) < 0.01 for t in thickness)
    evidence = [{"type": "json", "text": f"横梁 {len(comps)} 项；板厚 {thickness}"}]
    if has_ref:
        return RuleOutcome("pass", f"横梁板厚含基准 {ref_thickness}mm，规格一致", evidence)
    return RuleOutcome("warning", f"横梁板厚 {thickness} 未命中基准 {ref_thickness}mm，需人工复核", evidence)


def h_chas_04(ctx, rule) -> RuleOutcome:  # noqa: ANN001
    nails = _find_comps(ctx, "000A22G1B", "地板钉")
    corner = _find_comps(ctx, "000A22G1B", "角撑")
    evidence: list[dict] = []
    if nails:
        xs = [_translation(c)[0] for c in nails]
        xs = [x for x in xs if x is not None]
        spread = (max(xs) - min(xs)) if xs else 0
        spacing = spread / max(1, len(xs) - 1) if len(xs) > 1 else 0
        evidence.append({"type": "json", "text": f"地板钉 {len(nails)} 项；x 间距均值约 {spacing:.1f}mm"})
    if corner:
        evidence.append({"type": "json", "text": f"塑料角撑 {len(corner)} 项（前端避开判定依赖包围盒）"})
    if nails and corner:
        return RuleOutcome("pass", f"地板钉 {len(nails)} 项与塑料角撑 {len(corner)} 项排布数据可用", evidence)
    return RuleOutcome("warning", "地板钉或角撑数据缺失", evidence)


# ---------------------------------------------------------------------------
# registry
# ---------------------------------------------------------------------------
