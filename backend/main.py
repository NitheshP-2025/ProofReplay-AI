import os, random
from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel
try:
    from dotenv import load_dotenv; load_dotenv()
except ImportError:
    pass
from . import agents, band_bridge as band, db
from .memory import Memory
from .saas import CloudVault, REGRESSIONS
from .verification import CHECKS

db.init(); agents.commitment_agent()
app = FastAPI(title="ProofReplay AI")
ST = {"version": "v2", "regression": "none", "memory": True, "investigations": {}}
FRONT = os.path.join(db.ROOT, "frontend")

def mem(): return Memory("live", ST["memory"])
def cloud(): return CloudVault(ST["version"], ST["regression"])

class Release(BaseModel): version: str = "v3"; regression: str = "random"
class Check(BaseModel): check_id: str
class Cust(BaseModel): customer_id: str
class Toggle(BaseModel): enabled: bool

@app.get("/")
def index(): return FileResponse(os.path.join(FRONT, "index.html"))

@app.get("/api/state")
def state():
    return {"version": ST["version"], "memory_enabled": ST["memory"], "checks": CHECKS,
            "commitments": db.q("SELECT c.*, u.name FROM commitments c JOIN customers u USING(customer_id) WHERE check_id IS NOT NULL ORDER BY check_id, u.name"),
            "memory": mem().all() if ST["memory"] else Memory("live", True).all(),
            "approvals": [r["customer_id"] + ":" + r["check_id"] for r in db.q("SELECT * FROM approvals")],
            "investigations": ST["investigations"], "regressions_available": [k for k in REGRESSIONS if k != "none"]}

@app.post("/api/release")
def release(r: Release):
    reg = random.choice([k for k in REGRESSIONS if k != "none"]) if r.regression == "random" else r.regression
    ST.update(version=r.version, regression=reg, investigations={})
    band.publish("CI", "release", {"version": r.version})   # regression name intentionally NOT disclosed
    return {"released": r.version}

@app.post("/api/verify")
def verify(): return agents.verification_agent(cloud())

@app.post("/api/investigate")
def investigate(c: Check):
    inv = agents.faultreplay_agent(cloud(), c.check_id, mem())
    if inv["trigger"]:
        inv["impact"] = agents.impact_agent(c.check_id, inv["trigger"])
    ST["investigations"][c.check_id] = inv
    return inv

@app.post("/api/approve")
def approve(c: Cust):
    chk = next((k for k, v in ST["investigations"].items() if any(a["customer_id"] == c.customer_id for a in v.get("impact", {}).get("affected", []))), "")
    db.x("INSERT OR REPLACE INTO approvals(customer_id,check_id) VALUES(?,?)", (c.customer_id, chk))
    band.publish("Reviewer", "customer_message_approved", {"customer": c.customer_id})
    return {"ok": True}

@app.post("/api/resolve")
def resolve(c: Check):
    inv = ST["investigations"].get(c.check_id)
    if not inv or not inv.get("trigger"): return {"ok": False, "error": "investigate first"}
    ST["regression"] = "none"                      # developers ship the fix
    res = agents.verification_agent(cloud())
    passed = next(r for r in res if r["check"] == c.check_id)["passed"]
    note = agents.learning_agent(c.check_id, inv["trigger"], mem()) if passed else None
    return {"ok": passed, "verification": res, "learned": note}

@app.post("/api/memory")
def toggle(t: Toggle): ST["memory"] = t.enabled; return {"memory_enabled": t.enabled}

@app.post("/api/reset")
def reset():
    Memory("live", True).clear(); db.x("DELETE FROM approvals"); band.clear()
    ST.update(version="v2", regression="none", investigations={}); return {"ok": True}

@app.post("/api/benchmark")
def benchmark(): return agents.run_benchmark()

@app.get("/api/agent-log")
def log(): return band.LOG[-60:]
