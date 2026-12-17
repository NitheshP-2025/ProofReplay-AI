"""Band AI desktop bridge. Agents publish structured messages here. Messages are always kept in a local
log (shown in the UI) and, if BAND_WEBHOOK_URL is set, POSTed as JSON to that endpoint so a Band AI
desktop agent/room can consume them. Adapt `_deliver` to your Band AI SDK/room API."""
import json, os, time
import httpx
from . import db

LOG = []

def publish(agent, event, payload=None):
    msg = {"ts": time.strftime("%H:%M:%S"), "agent": agent, "event": event, "payload": payload or {}}
    LOG.append(msg); del LOG[:-200]
    _deliver(msg)
    return msg

def _deliver(msg):
    url = os.environ.get("BAND_WEBHOOK_URL")
    if not url:
        return
    try:
        httpx.post(url, json=msg, timeout=3)
    except Exception as e:
        print("[band] delivery failed:", e)

def clear():
    LOG.clear()
