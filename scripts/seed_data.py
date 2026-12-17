"""Generates synthetic customers + enterprise security questionnaires into data/. Deterministic."""
import csv, os, random
random.seed(26)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = os.path.join(ROOT, "data"); os.makedirs(os.path.join(D, "questionnaires"), exist_ok=True)
NAMES = [("Northwind Bank", "Banking"), ("MediCore Health", "Healthcare"), ("Aurora Logistics", "Logistics"),
         ("Helix Pharma", "Pharma"), ("Orbit Telecom", "Telecom"), ("Zenith Insurance", "Insurance"),
         ("BlueLeaf Retail", "Retail"), ("Vertex Energy", "Energy"), ("Lumen EdTech", "Education"),
         ("Pioneer Auto", "Automotive"), ("Crest Capital", "Fintech"), ("Meridian Travel", "Travel"),
         ("Falcon Defence Systems", "Aerospace"), ("Nimbus Media", "Media"), ("Cedar Foods", "FMCG")]
Q = {"backup_restore": [("Can you restore all customer records, including attachments and custom fields, from previous software versions?",
                         "Yes. Full restore from any supported prior version is tested quarterly."),
                        ("What is your backup recovery capability and how often is restore tested?",
                         "Daily backups; restores are validated against the original dataset each release.")],
     "data_export": [("Can customers export all of their data, including attachments and custom fields, in a portable format?",
                      "Yes. Complete exports are available in CSV and JSON."),
                     ("Describe your data export options and completeness guarantees.",
                      "Self-service export of all records and fields in CSV or JSON.")],
     "session_expiry": [("Do you enforce session timeout after inactivity? Specify the duration.",
                         "Yes. All sessions expire after 30 minutes of inactivity."),
                        ("How are idle sessions terminated for administrators and SSO users?",
                         "Administrator and SSO sessions follow the same 30-minute idle expiry.")]}
OTHER = [("Is customer data encrypted at rest?", "Yes, AES-256."), ("Do you enforce MFA for staff?", "Yes, for all staff."),
         ("How often are penetration tests performed?", "Annually by an independent firm."),
         ("List your subprocessors.", "Cloud hosting and email delivery providers; list available on request."),
         ("What is your incident notification window?", "72 hours."), ("Do you hold a SOC 2 Type II report?", "Yes."),
         ("Where is customer data hosted?", "Customer-selected region.")]
with open(os.path.join(D, "customers.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["customer_id", "name", "industry", "plan", "uses_custom_fields", "uses_attachments", "large_data",
                "legacy_backups", "export_format", "has_admins", "sso", "renewal_days"])
    for i, (n, ind) in enumerate(NAMES, 1):
        w.writerow([f"C{i:03d}", n, ind, random.choice(["Enterprise", "Business"]), *[random.randint(0, 1) for _ in range(4)],
                    random.choice(["csv", "json"]), random.randint(0, 1), random.randint(0, 1), random.choice([20, 45, 80, 140, 220, 330])])
for i, (n, _) in enumerate(NAMES, 1):
    rows = [random.choice(v) for v in Q.values()] + random.sample([x for v in Q.values() for x in v], 2) + random.sample(OTHER, 4)
    rows = list(dict.fromkeys(rows)); random.shuffle(rows)
    with open(os.path.join(D, "questionnaires", f"{n.replace(' ', '_')}_SIG.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["customer_id", "question", "answer"])
        for q, a in rows: w.writerow([f"C{i:03d}", q, a])
print("seeded", len(NAMES), "customers")
