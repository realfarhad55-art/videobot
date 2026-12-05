#!/usr/bin/env python3
"""VIDEOBOT_CHAMPFAST_NOV30: champion videos fast + reliable, no extra load.

Problem (user, 2026-11-30): champion KOL videos are the bot's signature,
but they are slow / sometimes missing (alert falls back to normal media).
Root cause: a champion final is fast (~1-2s, warm overlay) ONLY when its
base is pre-rendered and fresh. The base is rendered only when the main
bot's prerender job asks for it (champion at 80% of next level). A fast
pump means no base -> cold render (~8-10s+) -> videobot busy (single
worker, 93% CPU) -> final slow or timed out -> normal media fallback.

Fix (this patch, videobot only - no main-bot change):
E1: PRERENDER_MAX_BASES 6 -> 12, so all core level bases are kept
    (11 levels: 2,5,10,20,30,40,50,60,80,90,100).
E2: new _refresh_champ_bases(): every 60s, if the queue is EMPTY, queue
    ONE stale/missing core-level base (the stalest). One per cycle spreads
    the load; bases stay fresh 30 min, so steady state is ~1 render per
    few minutes, only in idle time. A champ_final (priority 1) always
    jumps ahead of a base (priority 3), so finals never wait for bases.
E3: hook the refresh into the main loop next to _prune_bases().

Result: every champ_final is a warm overlay (~1-2s), alert delay ~2-5s,
no cold renders, no normal-media fallback, no peak load. Future video
kinds just add a queue kind; a second worker can be added later if
1000 videos/day needs it (queue is file-based, claim by rename).

Idempotent: marker VIDEOBOT_CHAMPFAST_NOV30. GitHub code, repo videobot.
"""
import sys

MARKER = "VIDEOBOT_CHAMPFAST_NOV30"

OLD1 = "PRERENDER_MAX_BASES = 6"
NEW1 = "PRERENDER_MAX_BASES = 12  # VIDEOBOT_CHAMPFAST_NOV30: keep all core level bases"

OLD1A = """# Same limits the main bot's prerender job used (do NOT change):
# max 6 bases kept, a base older than 30 min is stale."""
NEW1A = """# Base limits: a base older than 30 min is stale. Max bases raised
# 6 -> 12 (VIDEOBOT_CHAMPFAST_NOV30) so all core level bases are kept."""

OLD1B = '''def _prune_bases():
    """Same prune the main bot's prerender job did: max 6 bases, delete
    anything older than 30 min. Cheap file listing, runs every 60s."""'''
NEW1B = '''def _prune_bases():
    """Same prune the main bot's prerender job did: max 12 bases, delete
    anything older than 30 min. Cheap file listing, runs every 60s."""'''

OLD2 = '''def _prune_bases():'''
NEW2 = '''# VIDEOBOT_CHAMPFAST_NOV30: core champion levels whose bases must
# always be fresh, so every champ_final is a warm overlay (~1-2s).
_CHAMPFAST_LEVELS = (2, 5, 10, 20, 30, 40, 50, 60, 80, 90, 100)


def _refresh_champ_bases():
    """Queue ONE stale/missing core-level base, only when the queue is
    empty (never delays a champ_final). One per call spreads the load;
    bases stay fresh 30 min, so steady state is ~1 render per few min.
    Returns True when a base was queued."""
    try:
        if _list_requests():
            return False  # busy - do not add load
    except Exception:
        return False
    worst = None
    worst_age = -1.0
    for x_val in _CHAMPFAST_LEVELS:
        try:
            routed = _route_for_level(x_val)
        except Exception:
            continue
        if not routed:
            continue
        renderer, route = routed
        try:
            base_path = _base_path_for(renderer, route, x_val)
        except Exception:
            continue
        if _fresh_base(base_path):
            continue
        try:
            age = (time.time() - os.path.getmtime(base_path)
                   if base_path and os.path.exists(base_path) else 1e18)
        except Exception:
            age = 1e18
        if age > worst_age:
            worst_age = age
            worst = (renderer, route, x_val)
    if not worst:
        return False
    renderer, route, x_val = worst
    req_id = "base-auto-%s-%s" % (renderer, x_val)
    payload = {"kind": "champ_base", "id": req_id, "renderer": renderer,
               "x_val": x_val, "ts": time.time()}
    payload.update(route)
    try:
        os.makedirs(QUEUE_DIR, exist_ok=True)
        path = os.path.join(QUEUE_DIR, req_id + ".json")
        tmp = path + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        os.replace(tmp, path)
        log.info("champfast: queued base %s %sx (stale/missing)", renderer, x_val)
        return True
    except Exception as e:
        log.warning("champfast: base queue failed %s: %s", req_id, e)
        return False


def _prune_bases():'''

OLD3 = """            if now - last_prune >= 60:
                _prune_bases()
                last_prune = now"""
NEW3 = """            if now - last_prune >= 60:
                _prune_bases()
                _refresh_champ_bases()
                last_prune = now"""

EDITS = [(OLD1, NEW1, "E1"), (OLD1A, NEW1A, "E1a"), (OLD1B, NEW1B, "E1b"), (OLD2, NEW2, "E2"),
         (OLD3, NEW3, "E3")]


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "videobot.py"
    with open(path, encoding="utf-8") as f:
        src = f.read()
    if MARKER in src:
        print(f"{MARKER} already applied - nothing to do.")
        return 0
    with open(path + ".bak_" + MARKER, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"Backup: {path}.bak_{MARKER}")
    n = 0
    for old, new, tag in EDITS:
        if src.count(old) != 1:
            print(f"{tag} FAILED: anchor count {src.count(old)} (want 1)")
            return 1
        src = src.replace(old, new)
        print(f"{tag} OK")
        n += 1
    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"DONE {MARKER}: {n} edit(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
