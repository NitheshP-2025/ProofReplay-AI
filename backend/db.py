import csv, glob, os, sqlite3
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
DB_PATH = os.environ.get("PROOFREPLAY_DB", os.path.join(DATA, "proofreplay.db"))

def conn():
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c

def init(reset=False):
    if reset and os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    c = conn()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS customers(customer_id TEXT PRIMARY KEY, name TEXT, industry TEXT, plan TEXT,
      uses_custom_fields INT, uses_attachments INT, large_data INT, legacy_backups INT,
      export_format TEXT, has_admins INT, sso INT, renewal_days INT);
    CREATE TABLE IF NOT EXISTS commitments(id INTEGER PRIMARY KEY AUTOINCREMENT, customer_id TEXT, source TEXT,
      question TEXT, answer TEXT, check_id TEXT);
    CREATE TABLE IF NOT EXISTS memory(id INTEGER PRIMARY KEY AUTOINCREMENT, bank TEXT, kind TEXT, check_id TEXT,
      data TEXT, text TEXT, ts DATETIME DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS approvals(customer_id TEXT PRIMARY KEY, check_id TEXT, approved_at DATETIME DEFAULT CURRENT_TIMESTAMP);
    """)
    if not c.execute("SELECT COUNT(*) FROM customers").fetchone()[0]:
        for r in csv.DictReader(open(os.path.join(DATA, "customers.csv"), encoding="utf-8")):
            c.execute("INSERT INTO customers VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", list(r.values()))
        for f in sorted(glob.glob(os.path.join(DATA, "questionnaires", "*.csv"))):
            for r in csv.DictReader(open(f, encoding="utf-8")):
                c.execute("INSERT INTO commitments(customer_id,source,question,answer) VALUES(?,?,?,?)",
                          (r["customer_id"], os.path.basename(f), r["question"], r["answer"]))
    c.commit(); c.close()

def q(sql, args=()):
    c = conn(); rows = [dict(r) for r in c.execute(sql, args)]; c.close(); return rows

def x(sql, args=()):
    c = conn(); c.execute(sql, args); c.commit(); c.close()
