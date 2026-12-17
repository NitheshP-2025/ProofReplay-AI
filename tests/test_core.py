import os, sys, tempfile
os.environ["PROOFREPLAY_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest
from fastapi.testclient import TestClient
from backend import agents, db
from backend.main import app
from backend.memory import Memory
from backend.saas import CloudVault, REGRESSIONS
from backend.verification import verify_all

def test_clean_release_passes():
    assert all(r["passed"] for r in verify_all(CloudVault("v3", "none")))

@pytest.mark.parametrize("reg", [k for k in REGRESSIONS if k != "none"])
def test_each_regression_detected_and_reproduced(reg):
    chk = REGRESSIONS[reg]["check"]
    failed = [r["check"] for r in verify_all(CloudVault("v3", reg)) if not r["passed"]]
    assert failed == [chk]
    inv = agents.faultreplay_agent(CloudVault("v3", reg), chk, Memory("t", False))
    assert inv["reproduced"] and inv["trigger"] == REGRESSIONS[reg]["trigger"]

def test_commitments_mapped_and_impact():
    assert db.q("SELECT COUNT(*) n FROM commitments WHERE check_id IS NOT NULL")[0]["n"] > 20
    imp = agents.impact_agent("backup_restore", {"backup_version": "v2", "custom_fields": True})
    assert imp["commitments_relevant"] > 0 and len(imp["affected"]) + imp["unaffected_count"] > 0

def test_memory_reduces_attempts():
    b = agents.run_benchmark()
    assert b["total_on"] < b["total_off"]

def test_api_flow():
    c = TestClient(app)
    c.post("/api/reset"); c.post("/api/release", json={"version": "v3", "regression": "export_custom_fields"})
    failed = [r["check"] for r in c.post("/api/verify").json() if not r["passed"]]
    assert failed == ["data_export"]
    inv = c.post("/api/investigate", json={"check_id": "data_export"}).json()
    assert inv["trigger"] == {"format": "json", "custom_fields": True}
    cid = inv["impact"]["affected"][0]["customer_id"] if inv["impact"]["affected"] else None
    if cid: assert c.post("/api/approve", json={"customer_id": cid}).json()["ok"]
    assert c.post("/api/resolve", json={"check_id": "data_export"}).json()["ok"]
    inv2 = c.post("/api/investigate", json={"check_id": "data_export"}).json()
    assert not inv2["reproduced"]
    assert any(m["kind"] == "failure_pattern" for m in c.get("/api/state").json()["memory"])
    assert c.get("/").status_code == 200
