"""CloudVault: a tiny sample SaaS with switchable versions and injectable regressions.
Every check is a real functional test against SQLite / real serialisation code."""
import csv, io, json, sqlite3

REGRESSIONS = {
    "none": {"check": None, "trigger": {}, "desc": "No regression"},
    "restore_custom_fields": {"check": "backup_restore", "trigger": {"backup_version": "v2", "custom_fields": True},
                              "desc": "v3 restore silently drops custom fields from v2 backups"},
    "restore_attachments": {"check": "backup_restore", "trigger": {"attachments": True, "large": True},
                            "desc": "restore truncates attachments on large datasets"},
    "export_attachments": {"check": "data_export", "trigger": {"format": "csv", "attachments": True},
                           "desc": "CSV export omits attachments"},
    "export_custom_fields": {"check": "data_export", "trigger": {"format": "json", "custom_fields": True},
                             "desc": "JSON export omits custom fields"},
    "session_admin_timeout": {"check": "session_expiry", "trigger": {"role": "admin"},
                              "desc": "admin sessions use a 120 min timeout instead of 30"},
    "session_sso": {"check": "session_expiry", "trigger": {"sso": True},
                    "desc": "SSO sessions never expire"},
}


class CloudVault:
    def __init__(self, version="v3", regression="none"):
        self.version, self.regression = version, regression

    def _bug(self, check, params):
        r = REGRESSIONS.get(self.regression)
        return bool(r and r["check"] == check and all(params.get(k) == v for k, v in r["trigger"].items()))

    @staticmethod
    def _source_db(n, custom, attach):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE records(id INT, name TEXT, email TEXT, custom TEXT, attach TEXT)")
        for i in range(n):
            db.execute("INSERT INTO records VALUES(?,?,?,?,?)",
                       (i, f"Account-{i}", f"user{i}@example.com",
                        json.dumps({"tier": "gold", "region": "IN"}) if custom else "{}",
                        f"file-{i}.pdf:" + "x" * 20 if attach else ""))
        return db

    @staticmethod
    def _rows(db):
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute("SELECT * FROM records ORDER BY id")]

    # ---- check 1: backup recovery -------------------------------------------------
    def backup_restore(self, p):
        n = 200 if p.get("large") else 5
        src = self._source_db(n, p.get("custom_fields"), p.get("attachments"))
        backup = json.dumps({"format": p.get("backup_version", "v3"), "rows": self._rows(src)})
        data = json.loads(backup)["rows"]
        bug = self._bug("backup_restore", p)
        for r in data:  # the "restore" code path; always reports success
            if bug and self.regression == "restore_custom_fields":
                r["custom"] = "{}"
            if bug and self.regression == "restore_attachments" and r["id"] >= 100:
                r["attach"] = ""
        dst = sqlite3.connect(":memory:")
        dst.execute("CREATE TABLE records(id INT, name TEXT, email TEXT, custom TEXT, attach TEXT)")
        dst.executemany("INSERT INTO records VALUES(:id,:name,:email,:custom,:attach)", data)
        a, b = self._rows(src), self._rows(dst)
        bad = [x["id"] for x, y in zip(a, b) if x != y]
        return (not bad and len(a) == len(b)), (
            f"restore reported success; {len(bad)}/{len(a)} records differ from original" if bad
            else f"{len(a)}/{len(a)} records restored identically")

    # ---- check 2: data export -----------------------------------------------------
    def data_export(self, p):
        src = self._source_db(25, p.get("custom_fields"), p.get("attachments"))
        rows, bug, fmt = self._rows(src), self._bug("data_export", p), p.get("format", "csv")
        out = []
        for r in rows:
            r = dict(r)
            if bug and self.regression == "export_attachments":
                r.pop("attach")
            if bug and self.regression == "export_custom_fields":
                r.pop("custom")
            out.append(r)
        if fmt == "csv":
            buf = io.StringIO()
            w = csv.DictWriter(buf, fieldnames=list(out[0].keys())); w.writeheader(); w.writerows(out)
            parsed = list(csv.DictReader(io.StringIO(buf.getvalue())))
        else:
            parsed = json.loads(json.dumps(out))
        missing = set()
        for src_r, got in zip(rows, parsed):
            for k, v in src_r.items():
                if str(v) not in ("", "{}") and str(got.get(k, "")) != str(v):
                    missing.add(k)
        return (not missing and len(parsed) == len(rows)), (
            f"export ({fmt}) lost fields: {sorted(missing)}" if missing else f"export ({fmt}) complete: {len(rows)} records")

    # ---- check 3: session expiry --------------------------------------------------
    def session_expiry(self, p):
        timeout = 30 * 60
        if self._bug("session_expiry", p):
            timeout = 120 * 60 if self.regression == "session_admin_timeout" else None
        idle = 31 * 60
        active = timeout is None or idle < timeout
        return (not active), f"session {'still ACTIVE' if active else 'expired'} after 31 min idle (policy: 30 min)"
