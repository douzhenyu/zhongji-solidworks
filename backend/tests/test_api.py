"""API smoke tests via TestClient (env configured in conftest: VLM_DRY_RUN=1)."""

from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


def _build_payload(data_dir: Path) -> dict:
    files = []
    for code in ("000A22G1G", "000A22G1B", "000A22G1E", "000A22G1F", "000A22G1R", "000A22G1S"):
        pdf = next(data_dir.glob(f"{code}_*.pdf"))
        files.append({"kind": "pdf", "path": str(pdf)})
        files.append({"kind": "api_json", "path": str(pdf.with_name(pdf.name.replace("_api.pdf", "_api.json")))})
        files.append({"kind": "spatial", "path": str(pdf.with_name(pdf.name.replace("_api.pdf", "_spatial.json")))})
    files.append({"kind": "docx", "path": str(next(data_dir.glob("*.docx")))})
    files.append({"kind": "trademark", "path": str(data_dir / "CIMC20GP_26A-00-页面.pdf")})
    return {
        "name": "smoke-test",
        "customer_inputs": {
            "tech_req": "外部颜色 RAL 9016，板厚 4.0mm，质保 5 年",
            "new_material": "",
            "revision_reason": {"type": "标准更新", "other_text": ""},
        },
        "files": files,
    }


def test_health() -> None:
    with TestClient(app) as client:
        resp = client.get("/api/v1/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["code"] == 0
        assert body["data"]["status"] == "ok"
        assert body["data"]["db_writable"] is True
        assert body["data"]["vlm_configured"] is False  # key removed in conftest
        assert body["data"]["vlm_dry_run"] is True


def test_rulesets_contract() -> None:
    with TestClient(app) as client:
        resp = client.get("/api/v1/rulesets")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["total"] == 40
        assert len(data["items"]) == 40
        required = {"rule_key", "domain", "title", "source", "priority", "is_starred", "on_missing"}
        assert required <= set(data["items"][0].keys())


def test_full_pipeline(real_docx_path) -> None:  # noqa: ANN001
    data_dir = real_docx_path.parent
    with TestClient(app) as client:
        payload = _build_payload(data_dir)
        create = client.post("/api/v1/projects", json=payload)
        assert create.status_code == 201, create.text
        project = create.json()["data"]
        pid = project["id"]
        assert project["status"] == "created"

        start = client.post(f"/api/v1/projects/{pid}/start")
        assert start.status_code == 200, start.text
        assert start.json()["data"]["task_status"] == "running"

        # poll until all 40 items leave pending (dry-run VLM is fast)
        deadline = time.time() + 90
        done = 0
        while time.time() < deadline:
            resp = client.get(f"/api/v1/projects/{pid}/rules")
            items = resp.json()["data"]["items"]
            done = sum(1 for i in items if i["verdict"] != "pending")
            if done == 40:
                break
            time.sleep(1.0)
        assert done == 40, f"only {done}/40 finished"

        detail = client.get(f"/api/v1/projects/{pid}").json()["data"]
        assert detail["project"]["status"] in ("completed", "running", "aggregating")
        assert detail["summary"]["pending"] == 0

        # report
        report = client.get(f"/api/v1/projects/{pid}/report", params={"format": "md"})
        assert report.status_code == 200
        assert "# 审图报告" in report.json()["data"]["content"]
