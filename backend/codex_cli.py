from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


class CodexCliError(RuntimeError):
    pass


_BBOX_SCHEMA = {
    "type": "object",
    "properties": {name: {"type": "number", "minimum": 0, "maximum": 1} for name in ("x", "y", "width", "height")},
    "required": ["x", "y", "width", "height"],
    "additionalProperties": False,
}

_EVIDENCE_SCHEMA = {
    "type": "object",
    "properties": {
        "page": {"type": "integer", "minimum": 1},
        "role": {"type": "string", "enum": ["specification", "general", "door_end", "side", "front_end", "underframe", "roof", "marking"]},
        "source_text": {"type": "string"},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "bbox": _BBOX_SCHEMA,
    },
    "required": ["page", "role", "source_text", "confidence", "bbox"],
    "additionalProperties": False,
}

_JUDGEMENT_SCHEMA = {
    "type": "object",
    "properties": {
        "check_id": {"type": "string", "pattern": "^C(?:0[1-9]|[1-3][0-9]|40)$"},
        "status": {"type": "string", "enum": ["pass", "finding", "review_required", "not_applicable", "extraction_failed", "unreviewable"]},
        "reason": {"type": "string"},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "evidence": {"type": "array", "items": _EVIDENCE_SCHEMA},
    },
    "required": ["check_id", "status", "reason", "confidence", "evidence"],
    "additionalProperties": False,
}

PAGE_SCHEMA = {
    "type": "object",
    "properties": {
        "role": {"type": "string", "enum": ["general", "door_end", "side", "front_end", "underframe", "roof", "marking"]},
        "title": {"type": "string"},
        "observations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "check_id": {"type": "string", "pattern": "^C(?:0[1-9]|[1-3][0-9]|40)$"},
                    "attribute": {"type": "string"},
                    "value": {"type": ["string", "number", "boolean", "null"]},
                    "unit": {"type": "string"},
                    "present": {"type": "boolean"},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                    "source_text": {"type": "string"},
                    "bbox": _BBOX_SCHEMA,
                },
                "required": ["check_id", "attribute", "value", "unit", "present", "confidence", "source_text", "bbox"],
                "additionalProperties": False,
            },
        },
        "judgements": {"type": "array", "items": _JUDGEMENT_SCHEMA},
    },
    "required": ["role", "title", "observations", "judgements"],
    "additionalProperties": False,
}

CROSS_PAGE_SCHEMA = {
    "type": "object",
    "properties": {
        "results": {"type": "array", "items": _JUDGEMENT_SCHEMA},
    },
    "required": ["results"],
    "additionalProperties": False,
}


class CodexCliClient:
    def __init__(self) -> None:
        self.binary = os.getenv("CODEX_CLI_BIN", "codex")
        self.model = os.getenv("CODEX_MODEL", "").strip()
        self.timeout = float(os.getenv("CODEX_CLI_TIMEOUT_SECONDS", "600"))

    def _run(self, prompt: str, schema: dict, jpeg: bytes | None = None) -> dict:
        binary = shutil.which(self.binary)
        if not binary:
            raise CodexCliError(f"Codex CLI not found: {self.binary}")
        with tempfile.TemporaryDirectory(prefix="zhongji-codex-") as directory:
            workdir = Path(directory)
            schema_path = workdir / "schema.json"
            output_path = workdir / "output.json"
            schema_path.write_text(json.dumps(schema, ensure_ascii=False), encoding="utf-8")
            command = [
                binary, "exec", "--ephemeral", "--ignore-user-config", "--skip-git-repo-check",
                "--sandbox", "read-only", "--color", "never", "--output-schema", str(schema_path),
                "--output-last-message", str(output_path), "--cd", str(workdir),
            ]
            if self.model:
                command.extend(["--model", self.model])
            if jpeg is not None:
                image_path = workdir / "page.jpg"
                image_path.write_bytes(jpeg)
                command.extend(["--image", str(image_path)])
            command.append("-")
            try:
                completed = subprocess.run(command, input=prompt, text=True, capture_output=True, timeout=self.timeout, check=False)
            except subprocess.TimeoutExpired as exc:
                raise CodexCliError(f"Codex CLI timed out after {self.timeout:g}s") from exc
            if completed.returncode:
                detail = (completed.stderr or completed.stdout).strip()[-1500:]
                raise CodexCliError(f"Codex CLI exited {completed.returncode}: {detail}")
            try:
                return json.loads(output_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise CodexCliError("Codex CLI did not return valid structured JSON") from exc

    def complete_json(self, prompt: str, jpeg: bytes, label: str) -> dict:
        return self._run(f"{prompt}\nIMAGE LABEL: {label}", PAGE_SCHEMA, jpeg)

    def complete_cross_page_json(self, prompt: str) -> dict:
        return self._run(prompt, CROSS_PAGE_SCHEMA)
