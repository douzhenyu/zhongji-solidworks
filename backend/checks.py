from __future__ import annotations


DRAWING_ROLES = (
    "general",
    "door_end",
    "side",
    "front_end",
    "underframe",
    "roof",
    "marking",
)

PAGE_AGGREGATE_CHECK_IDS = frozenset({"C38", "C39", "C40"})

# Stable 20GP target families. Repeated instances use `<target_id>:<instance>`.
COMPLETENESS_TARGETS = {
    "C39": {
        "general": (
            ("general.roof_wall_joints", "总图剖面中的屋面与侧墙/端墙防水接缝"),
            ("general.wall_base_joints", "总图剖面中的侧墙/端墙与底架连接接缝"),
            ("general.floor_perimeter", "总图剖面中的地板周边防水接缝"),
        ),
        "door_end": (
            ("door_end.gasket_back", "门封背面"),
            ("door_end.frame_perimeter", "门框周边"),
            ("door_end.hinge_interfaces", "铰链接合面"),
            ("door_end.sill_header_joints", "门槛和门楣接缝"),
        ),
        "side": (
            ("side.ventilator_edges", "每个通风器边缘"),
            ("side.ventilator_fasteners", "每个通风器紧固点"),
        ),
        "front_end": (
            ("front_end.pp_floor_supports", "左右 PP 地板支撑安装面"),
            ("front_end.overlap_waterproof_joints", "端部重叠和防水接缝"),
        ),
        "underframe": (
            ("underframe.floor_perimeter", "地板周边"),
            ("underframe.inside_overlaps", "内部重叠接缝"),
            ("underframe.fastener_holes", "螺栓和螺母孔"),
            ("underframe.water_entry_points", "图示可能漏水位置"),
        ),
        "marking": (("marking.nameplate_mount", "铭牌安装面"),),
    },
    "C40": {
        "general": (("general.assembly_joints", "主要装配连接剖面"),),
        "door_end": (
            ("door_end.frame_panel_joints", "门框、门板、门槛、门楣和角柱连接"),
            ("door_end.hinge_joints", "铰链连接"),
            ("door_end.lashing_reinforcement_joints", "拉筋和加强板连接"),
        ),
        "side": (
            ("side.panel_butt_joints", "侧板拼缝"),
            ("side.panel_rail_joints", "侧板与上下侧梁连接"),
            ("side.lashing_ring_joints", "绳环安装连接"),
        ),
        "front_end": (
            ("front_end.panel_butt_joints", "前墙拼缝"),
            ("front_end.panel_frame_joints", "前墙与框架、角柱和上下梁连接"),
            ("front_end.lashing_reinforcement_joints", "拉筋和加强板连接"),
        ),
        "underframe": (
            ("underframe.crossmember_side_rail_joints", "横梁与底侧梁连接"),
            ("underframe.fork_pocket_joints", "叉槽板连接"),
            ("underframe.gusset_reinforcement_joints", "三角板和加强板连接"),
            ("underframe.lashing_hook_joints", "绳环及门钩连接"),
        ),
        "roof": (
            ("roof.panel_butt_joints", "顶板拼缝"),
            ("roof.perimeter_joints", "顶板周边连接"),
        ),
        "marking": (),
    },
}

def _check(check_id: str, section: str, title: str, roles: tuple[str, ...], kind: str, rule: dict | None = None) -> dict:
    return {
        "check_id": check_id,
        "section": section,
        "title": title,
        "roles": roles,
        "kind": kind,
        "rule": rule,
        "severity": (rule or {}).get("severity", "medium"),
    }


# Versioned in code on purpose: the POC has no rule-management UI.
CHECKLIST_VERSION = "22"
CHECKS = (
    _check("C01", "说明书", "重点核实说明书、总图、部件图的图号、版本号是否保持一致", ("specification", "general", "door_end", "side", "front_end", "underframe", "roof", "marking"), "consistency"),
    _check("C02", "说明书", "核实说明书的Revision list是否包含了所有需要更改的信息", ("specification",), "external"),
    _check("C03", "说明书", "核实主要变更点是否已体现在说明书中", ("specification",), "external"),
    _check("C04", "说明书", "核实说明书中引用的标准是否最新", ("specification",), "external"),
    _check("C05", "说明书", "核实页脚部分联系人信息是否已更新", ("specification",), "external"),
    _check("C06", "说明书", "重点关注外、内面漆颜色是否正确", ("specification",), "external"),
    _check("C07", "说明书", "重点关注商标材质是否正确", ("specification", "marking"), "marking_material"),
    _check("C08", "说明书", "重点关注原材料质保年限是否正确", ("specification",), "warranty"),
    _check("C09", "总图", "核实总图中的内外部尺寸、容积等是否正确", ("specification", "general"), "consistency", {"type": "equality", "expected_source": {"role": "specification", "attributes": ("external_length", "external_width", "external_height", "internal_length", "internal_width", "internal_height", "volume")}, "actual_source": {"role": "general", "attributes": ("external_length", "external_width", "external_height", "internal_length", "internal_width", "internal_height", "volume")}, "normalizer": "unit", "applicability": "all", "match": "attribute", "missing_expected": "extraction_failed", "missing_actual": "extraction_failed", "severity": "high"}),
    _check("C10", "总图", "重点核实总图中净重、堆码、地板强度是否正确", ("specification", "general"), "consistency"),
    _check("C11", "总图", "核实总图中的锁杆排布、通风器位置、地板钉排布是否正确", ("specification", "general", "door_end", "side", "underframe"), "consistency"),
    _check("C12", "总图", "核实客户要求变更的板厚、特殊要求等是否已体现总图中", ("general",), "external"),
    _check("C13", "总图", "重点检查前后角柱拉筋、顶、底侧梁绳环的排布、规格", ("specification", "general"), "consistency"),
    _check("C14", "门端图", "重点核实门铰链、门绳、门封铆钉选用是否正确", ("specification", "door_end"), "consistency"),
    _check("C15", "门端图", "核实门封胶条是否有大包胶、门封压条是否为ABS", ("specification", "door_end"), "door_gasket", {"type": "set_membership", "expected_source": {"role": "specification", "attributes": ("gasket_retainer.allowed_materials",)}, "actual_source": {"role": "door_end", "attributes": ("gasket_retainer.horizontal.material", "gasket_retainer.vertical.material")}, "normalizer": "material_alias", "applicability": "all", "missing_expected": "extraction_failed", "missing_actual": "extraction_failed", "severity": "high"}),
    _check("C16", "门端图", "核实密封胶颜色是否与外面漆颜色相符", ("specification", "door_end"), "no_reference"),
    _check("C17", "门端图", "门铰链打胶注释是否指对位置", ("door_end",), "visual"),
    _check("C18", "门端图", "焊接符号是否发生偏移", ("door_end",), "visual", {"type": "spatial_relation", "expected_source": {"value": "on_joint"}, "actual_source": {"role": "door_end", "attributes": ("weld_symbol.endpoint_state",)}, "normalizer": "position", "applicability": "all", "missing_expected": "unreviewable", "missing_actual": "review_required", "severity": "medium"}),
    _check("C19", "门端图", "检查锁杆是整套还是散件、后角柱拉筋排布", ("specification", "door_end"), "locking_and_rear_lashing"),
    _check("C20", "侧板图", "检查通风器是否标注打胶", ("side",), "visual"),
    _check("C21", "侧板图", "检查通风器铆钉是否标注打胶", ("side",), "visual"),
    _check("C22", "侧板图", "检查顶侧梁绳环、通风器排布和数量", ("specification", "side"), "consistency"),
    _check("C23", "底架图", "检查底角件三角板、鹅颈槽封板板厚", ("specification", "underframe"), "no_reference"),
    _check("C24", "前端图", "检查前角柱拉筋排布、规格", ("specification", "front_end"), "consistency"),
    _check("C25", "前端图", "40HC前端下梁是否标注了焊缝朝向", ("specification", "front_end"), "no_reference"),
    _check("C26", "前端图", "塑料地板支撑是否有打胶注释，焊接的是否有多余注释", ("front_end",), "visual"),
    _check("C27", "底架图", "检查地板钉下沉深度是否与说明书相符", ("specification", "underframe"), "consistency", {"type": "range", "expected_source": {"role": "specification", "attributes": ("floor_nail.countersink_depth",)}, "actual_source": {"role": "underframe", "attributes": ("floor_nail.countersink_depth",)}, "normalizer": "tolerance_range", "applicability": "all", "missing_expected": "extraction_failed", "missing_actual": "extraction_failed", "severity": "high"}),
    _check("C28", "底架图", "检查鹅颈槽地板角钢是否需要海绵条", ("specification", "underframe"), "conditional"),
    _check("C29", "底架图", "检查宽/底横梁，短宽/底横梁板厚", ("specification", "underframe"), "crossmember_thickness"),
    _check("C30", "底架图", "检查地板钉排布、底架前端是否避开塑料角撑", ("specification", "underframe"), "floor_screw_support_avoidance"),
    _check("C31", "顶板图", "核实是否已增加一次成型顶板图", ("roof",), "visual", {"type": "presence", "expected_source": {"value": True}, "actual_source": {"role": "roof", "attributes": ("roof.forming_type",), "field": "present", "value_equals": "one_hit_option_detail_present"}, "normalizer": None, "applicability": "all", "missing_expected": "unreviewable", "missing_actual": "extraction_failed", "severity": "medium"}),
    _check("C32", "商标图", "重点检查四个视图（门板波形、通风器排布）是否与总图一致", ("general", "marking"), "consistency"),
    _check("C33", "商标图", "检查ISO标、重量标颜色是否与外面漆颜色匹配", ("specification", "marking"), "no_reference"),
    _check("C34", "商标图", "重点检查客户LOGO是否与客户技术文件/信息要求一致", ("marking",), "external"),
    _check("C35", "商标图", "重点核对重量标数值与说明书、总图是否一致，格式是否正确", ("specification", "general", "marking"), "consistency"),
    _check("C36", "商标图", "重点检查铭牌上客户公司名称和地址是否准确、完整", ("marking",), "external"),
    _check("C37", "商标图", "重点检查铭牌上试验数值是否准确", ("specification", "general", "marking"), "nameplate_test_values", {"type": "derived_formula", "expected_source": {"role": "specification", "attributes": ("stacking_test_load",), "unit": "kg/post"}, "actual_source": {"role": "marking", "attributes": ("csc.allowable_stacking_load_1_8g",), "unit": "kg"}, "normalizer": "unit", "applicability": "all", "formula": "stacking_1_8g", "options": {"abs_tol": 1.0}, "missing_expected": "extraction_failed", "missing_actual": "extraction_failed", "severity": "high"}),
    _check("C38", "图纸整体", "所有的钣金件是否标注了厚度尺寸", DRAWING_ROLES[1:], "visual"),
    _check("C39", "图纸整体", "打胶注释是否完整", ("general", "door_end", "side", "front_end", "underframe", "marking"), "visual"),
    _check("C40", "图纸整体", "焊接注释是否完整", DRAWING_ROLES, "visual"),
)

assert len(CHECKS) == 40 and [item["check_id"] for item in CHECKS] == [f"C{i:02d}" for i in range(1, 41)]
_RULE_FIELDS = {"type", "expected_source", "actual_source", "normalizer", "applicability", "missing_expected", "missing_actual", "severity"}
assert all(not item["rule"] or _RULE_FIELDS <= item["rule"].keys() for item in CHECKS)
assert all(not item["rule"] or item["rule"]["type"] in {"equality", "range", "set_membership", "presence", "spatial_relation", "derived_formula"} for item in CHECKS)
assert all(not item["rule"] or item["rule"]["normalizer"] in {None, "unit", "material_alias", "position", "tolerance_range"} for item in CHECKS)
assert all(not item["rule"] or item["rule"]["missing_expected"] in {"unreviewable", "extraction_failed", "review_required"} and item["rule"]["missing_actual"] in {"unreviewable", "extraction_failed", "review_required"} for item in CHECKS)
