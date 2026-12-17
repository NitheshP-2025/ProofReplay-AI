"""Memory module. Every retain/recall goes to Hindsight when HINDSIGHT_URL is set, and is mirrored in a
local SQLite table that holds the structured failure patterns used for experiment prioritisation.
enabled=False turns memory fully off (no recall, no retain) for the with/without comparison."""
import json, os
from . import db

_client = None
def _hs():
    global _client
    if _client is None:
        _client = False
        if os.environ.get("HINDSIGHT_URL"):
            try:
                from hindsight_client import Hindsight
                kw = {"base_url": os.environ["HINDSIGHT_URL"]}
                if os.environ.get("HINDSIGHT_API_KEY"):
                    kw["api_key"] = os.environ["HINDSIGHT_API_KEY"]
                _client = Hindsight(**kw)
            except Exception as e:
                print("[memory] Hindsight unavailable, using local mirror:", e)
    return _client or None


class Memory:
    def __init__(self, bank="live", enabled=True):
        self.bank, self.enabled = bank, enabled
        self.bank_id = f"proofreplay-{bank}"

    def retain(self, kind, check_id, data, text):
        if not self.enabled:
            return
        db.x("INSERT INTO memory(bank,kind,check_id,data,text) VALUES(?,?,?,?,?)",
             (self.bank, kind, check_id, json.dumps(data), text))
        c = _hs()
        if c:
            try:
                c.retain(bank_id=self.bank_id, content=text)
            except Exception as e:
                print("[memory] hindsight retain failed:", e)

    def triggers(self):
        """Structured failure patterns learned so far -> [(check_id, trigger_dict)]."""
        if not self.enabled:
            return []
        rows = db.q("SELECT check_id,data FROM memory WHERE bank=? AND kind='failure_pattern' ORDER BY id", (self.bank,))
        return [(r["check_id"], json.loads(r["data"])["trigger"]) for r in rows]

    def recall_text(self, query, limit=5):
        if not self.enabled:
            return []
        c = _hs()
        if c:
            try:
                res = c.recall(bank_id=self.bank_id, query=query)
                items = getattr(res, "results", res)
                return [getattr(i, "text", str(i)) for i in list(items)[:limit]]
            except Exception as e:
                print("[memory] hindsight recall failed:", e)
        rows = db.q("SELECT text FROM memory WHERE bank=? ORDER BY id DESC LIMIT ?", (self.bank, limit))
        return [r["text"] for r in rows]

    def all(self):
        return db.q("SELECT id,kind,check_id,text,ts FROM memory WHERE bank=? ORDER BY id DESC", (self.bank,))

    def clear(self):
        db.x("DELETE FROM memory WHERE bank=?", (self.bank,))
