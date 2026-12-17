"""Five specialised agents: Commitment, Verification, FaultReplay, Impact, Learning."""
import os, re
import httpx
from . import db, band_bridge as band
from .saas import CloudVault, REGRESSIONS
from .verification import CHECKS, DEFAULTS, grid, minimise, run_check, verify_all

KEYWORDS = [("backup_restore", ["restore", "backup", "recovery"]),
            ("data_export", ["export", "portable"]),
            ("session_expiry", ["session", "timeout", "idle", "inactivity"])]


def narrate(prompt, fallback):
    """Groq call with model fallback; deterministic fallback if no key or on any error."""
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        return fallback
    for model in (os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b"), os.environ.get("GROQ_FALLBACK_MODEL", "qwen/qwen3-32b")):
        try:
            r = httpx.post("https://api.groq.com/openai/v1/chat/completions",
                           headers={"Authorization": f"Bearer {key}"}, timeout=20,
                           json={"model": model, "temperature": 0.2, "max_tokens": 300,
                                 "messages": [{"role": "user", "content": prompt}]})
            r.raise_for_status()
            return re.sub(r"<think>.*?</think>", "", r.json()["choices"][0]["message"]["content"], flags=re.S).strip()
        except Exception as e:
            print(f"[llm] {model} failed: {e}")
    return fallback


# 1. Commitment Agent -----------------------------------------------------------
def commitment_agent():
    n = 0
    for r in db.q("SELECT id,question FROM commitments"):
        low = r["question"].lower()
        cid = next((c for c, kws in KEYWORDS if any(k in low for k in kws)), None)
        db.x("UPDATE commitments SET check_id=? WHERE id=?", (cid, r["id"]))
        n += cid is not None
    band.publish("Commitment Agent", "commitments_extracted", {"mapped_to_checks": n})
    return n


# 2. Verification Agent ---------------------------------------------------------
def verification_agent(app):
    res = verify_all(app)
    for r in res:
        band.publish("Verification Agent", "check_" + ("passed" if r["passed"] else "FAILED"),
                     {"check": r["check"], "detail": r["detail"]})
    return res


# 3. FaultReplay Agent ----------------------------------------------------------
def _score(check, combo, past):
    return sum((2 if pc == check else 1) * sum(1 for k, v in t.items() if combo.get(k) == v) for pc, t in past)


def faultreplay_agent(app, check, memory):
    combos, past = grid(check), memory.triggers()
    order = sorted(range(len(combos)), key=lambda i: (-_score(check, combos[i], past), i))
    recalled = memory.recall_text(f"failure patterns for {check}")
    log, first = [], None
    for n, i in enumerate(order, 1):
        c, s = combos[i], _score(check, combos[i], past)
        ok, detail = run_check(app, check, c)
        log.append({"n": n, "params": c, "passed": ok, "detail": detail, "memory_guided": s > 0})
        if not ok:
            first = c; break
        if s > 0:
            memory.retain("negative", check, {"params": c},
                          f"Memory hypothesis for {check} did not reproduce at {c}: passed.")
    out = {"check": check, "attempts": len(log), "experiments": log, "recalled": recalled,
           "memory_used": bool(past), "reproduced": first is not None, "trigger": None, "ablation_runs": 0}
    if first:
        out["trigger"], out["ablation_runs"] = minimise(app, check, first)
    band.publish("FaultReplay Agent", "reproduced" if first else "not_reproduced",
                 {"check": check, "attempts": len(log), "trigger": out["trigger"]})
    return out


# 4. Impact Agent ---------------------------------------------------------------
def _matches(c, trig):
    m = {"custom_fields": lambda v: bool(c["uses_custom_fields"]) == v,
         "attachments": lambda v: bool(c["uses_attachments"]) == v,
         "large": lambda v: bool(c["large_data"]) == v,
         "backup_version": lambda v: bool(c["legacy_backups"]) == (v == "v2"),
         "format": lambda v: c["export_format"] == v,
         "role": lambda v: bool(c["has_admins"]) == (v == "admin"),
         "sso": lambda v: bool(c["sso"]) == v}
    return all(m[k](v) for k, v in trig.items())


def impact_agent(check, trigger):
    coms = db.q("SELECT * FROM commitments WHERE check_id=?", (check,))
    custs = {c["customer_id"]: c for c in db.q("SELECT * FROM customers")}
    ids = sorted({c["customer_id"] for c in coms})
    affected = [custs[i] for i in ids if _matches(custs[i], trigger)]
    safe = [custs[i] for i in ids if not _matches(custs[i], trigger)]
    renewals = [c for c in affected if int(c["renewal_days"]) <= 90]
    fb = ("Dear {customer} team, during a routine verification we found that a recent release may affect "
          f"a previous security commitment ({CHECKS[check]}). We are validating the impact for your configuration "
          "and will share findings and next steps shortly.")
    draft = narrate("Write a short, factual, non-alarming customer notice (max 70 words) that a software release "
                    f"may have affected a previous security commitment about: {CHECKS[check]}. Use the placeholder "
                    "{customer} for the customer name. No blame, no unverified claims.", fb)
    res = {"check": check, "questionnaires_analysed": len({c['source'] for c in coms}),
           "commitments_relevant": len(coms), "affected": affected, "unaffected_count": len(safe),
           "renewals_soon": [c["customer_id"] for c in renewals],
           "draft": draft, "evidence": f"Minimal reproducible trigger: {trigger}"}
    band.publish("Impact Agent", "impact_assessed", {"affected": len(affected), "renewals": len(renewals)})
    return res


# 5. Learning Agent -------------------------------------------------------------
def learning_agent(check, trigger, memory, fix_note="Fix released and re-verified."):
    text = (f"Verified failure pattern for {check}: reproduced when {trigger}. {fix_note} "
            "Prioritise this condition in future releases.")
    memory.retain("failure_pattern", check, {"trigger": trigger}, text)
    band.publish("Learning Agent", "pattern_retained", {"check": check, "trigger": trigger})
    return text


def run_benchmark():
    """Investigate the same sequence of regressions with memory OFF vs ON (memory accumulates across runs)."""
    from .memory import Memory
    order = ["restore_custom_fields", "export_custom_fields", "restore_attachments",
             "export_attachments", "session_admin_timeout", "session_sso"]
    mem = Memory("bench", True); mem.clear()
    off_m = Memory("bench_off", False)
    rows = []
    for reg in order:
        app, chk = CloudVault("v3", reg), REGRESSIONS[reg]["check"]
        a_off = faultreplay_agent(app, chk, off_m)
        a_on = faultreplay_agent(app, chk, mem)
        learning_agent(chk, a_on["trigger"], mem)
        rows.append({"regression": reg, "check": chk, "attempts_off": a_off["attempts"], "attempts_on": a_on["attempts"]})
    mem.clear()
    return {"rows": rows, "total_off": sum(r["attempts_off"] for r in rows), "total_on": sum(r["attempts_on"] for r in rows),
            "note": "Demo benchmark on synthetic regressions; memory accumulates across the sequence. Not a statistical claim."}
