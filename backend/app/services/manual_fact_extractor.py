"""One-call AI extraction for all non-identity manual checks."""

from __future__ import annotations

import json

from app.services.doc_parser import ManualDoc
from app.services.vlm_client import VLMClient


class ManualFactExtractor:
    def __init__(self, model: VLMClient) -> None:
        self.model = model

    async def extract(self, manual: ManualDoc, inputs: dict) -> dict:
        tech_req = str(inputs.get("tech_req") or "")
        revision_reason = inputs.get("revision_reason") or {}
        prompt = f"""你是集装箱技术说明书信息抽取器。只提取事实，不根据常识补全，不联网。
把客户要求拆成原子检查点，并在说明书中寻找逐字证据。找不到时 status=missing，语义不唯一时 status=uncertain。
严格返回以下 JSON，不要增加字段：
{{
  "change_checks": [{{"requirement":"", "status":"found|missing|uncertain", "evidence":""}}],
  "revision_items": [{{"text":"", "evidence":""}}],
  "contacts": [{{"name":"", "email":"", "phone":"", "evidence":""}}],
  "paint": {{
    "exterior": {{"color":"", "ral":"", "evidence":""}},
    "interior": {{"color":"", "ral":"", "evidence":""}}
  }},
  "trademark": {{"material":"", "evidence":""}},
  "guarantees": [{{"subject":"", "duration":null, "unit":"年|月", "conditions":"", "evidence":""}}],
  "requirements": {{
    "contacts": [{{"name":"", "email":"", "phone":""}}],
    "paint": {{"exterior": {{"color":"", "ral":""}}, "interior": {{"color":"", "ral":""}}}},
    "trademark": {{"material":""}},
    "guarantees": [{{"subject":"", "duration":null, "unit":"年|月", "conditions":""}}]
  }}
}}

客户技术要求：
{tech_req}

修改原因：
{json.dumps(revision_reason, ensure_ascii=False)}

说明书全文：
{manual.full_text[:100_000]}
"""
        facts = await self.model.chat_json(prompt)
        return facts if isinstance(facts, dict) else {}
