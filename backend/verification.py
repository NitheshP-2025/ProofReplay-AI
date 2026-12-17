"""SQLite-backed verification engine: smoke checks, experiment grids, minimal-failure ablation."""
import itertools

CHECKS = {
    "backup_restore": "Backup recovery completeness",
    "data_export": "Data export completeness",
    "session_expiry": "Session inactivity expiry",
}
DOMAINS = {
    "backup_restore": {"backup_version": ["v3", "v2"], "custom_fields": [False, True],
                       "attachments": [False, True], "large": [False, True]},
    "data_export": {"format": ["csv", "json"], "custom_fields": [False, True], "attachments": [False, True]},
    "session_expiry": {"role": ["user", "admin"], "sso": [False, True]},
}
DEFAULTS = {c: {k: v[0] for k, v in d.items()} for c, d in DOMAINS.items()}
SMOKE = {  # headline scenarios that the customer promises cover
    "backup_restore": [{"backup_version": "v2", "custom_fields": True, "attachments": True, "large": True}],
    "data_export": [{"format": "csv", "custom_fields": True, "attachments": True},
                    {"format": "json", "custom_fields": True, "attachments": True}],
    "session_expiry": [{"role": "user", "sso": False}, {"role": "admin", "sso": True}],
}


def run_check(app, check, params):
    return getattr(app, check)(params)


def verify_all(app):
    out = []
    for check in CHECKS:
        details, ok = [], True
        for p in SMOKE[check]:
            r, d = run_check(app, check, p)
            ok &= r; details.append(d)
        out.append({"check": check, "title": CHECKS[check], "passed": ok, "detail": " | ".join(details)})
    return out


def grid(check):
    keys = list(DOMAINS[check])
    return [dict(zip(keys, vals)) for vals in itertools.product(*[DOMAINS[check][k] for k in keys])]


def minimise(app, check, failing):
    """Ablation: reset each non-default value (keep reset if it still fails); then mark default-valued
    params as essential if switching them away makes the failure disappear."""
    cur, runs = dict(failing), 0
    for k in list(cur):
        if cur[k] != DEFAULTS[check][k]:
            t = dict(cur); t[k] = DEFAULTS[check][k]; runs += 1
            ok, _ = run_check(app, check, t)
            if not ok:
                cur = t
    trigger = {k: v for k, v in cur.items() if v != DEFAULTS[check][k]}
    for k, v in cur.items():
        if v == DEFAULTS[check][k]:
            for alt in DOMAINS[check][k]:
                if alt != v:
                    t = dict(cur); t[k] = alt; runs += 1
                    if run_check(app, check, t)[0]:
                        trigger[k] = v; break
    return trigger, runs
