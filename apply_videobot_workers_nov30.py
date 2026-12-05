#!/usr/bin/env python3
"""VIDEOBOT_WORKERS_NOV30: second videobot worker, so a champion final
never waits behind a long base render.

Problem (user, 2026-11-30): a champ_base render took 98.6s (50x) and
videobot is single-worker. A champ_final arriving mid-render waits for
it to finish - up to ~100s - even though the final itself is a ~1-2s
warm overlay. Champion video is the bot's signature; it must be fast.

Fix (this patch, videobot only - applies on top of CHAMPFAST):
E1: _list_requests re-queues stale claims: a .claimed file older than
    10 min (longer than any render timeout, max 300s) is renamed back
    to .json, so a crashed worker never loses a request.
E2: _process_one claims the request file atomically (os.replace to
    <name>.json.claimed.<pid>) before rendering. Claimed files do not
    end with .json, so _list_requests never shows them to the other
    worker. Two workers can now render in parallel.
E3: main() accepts --worker N (default 0). Only worker 0 runs
    _prune_bases() + _refresh_champ_bases() (no duplicate base work).
    Both workers write the same heartbeat file.

Deploy: keep videobot.service as worker 0, add videobot-worker2.service
as worker 1 (same venv, same dir, ExecStart ... videobot.py --worker 1).
Both services Restart=on-failure, independent. Rollback: stop + disable
videobot-worker2.service, restore videobot.py.bak_VIDEOBOT_WORKERS_NOV30.

Idempotent: marker VIDEOBOT_WORKERS_NOV30. GitHub code, repo videobot.
"""
import sys

MARKER = "VIDEOBOT_WORKERS_NOV30"

OLD1 = '''def _list_requests():
    try:
        names = [f for f in os.listdir(QUEUE_DIR) if f.endswith(".json")]
    except Exception:
        return []'''
NEW1 = '''def _list_requests():
    # VIDEOBOT_WORKERS_NOV30: re-queue claims abandoned by a dead worker
    # FIRST, so the renamed-back file is visible in this same listing.
    # A claim older than 10 min (max render timeout is 300s) means its
    # worker is gone; rename it back so the other worker picks it up.
    try:
        for f in os.listdir(QUEUE_DIR):
            if ".claimed." in f:
                p = os.path.join(QUEUE_DIR, f)
                try:
                    if time.time() - os.path.getmtime(p) > 600:
                        os.replace(p, p.split(".claimed.")[0])
                except Exception:
                    pass
    except Exception:
        pass
    try:
        names = [f for f in os.listdir(QUEUE_DIR) if f.endswith(".json")]
    except Exception:
        return []'''

OLD2 = '''def _process_one(req):
    kind = req.get("kind")
    req_id = req.get("id") or os.path.splitext(
        os.path.basename(req.get("_file", "x.json")))[0]
    fn = _RENDERERS.get(kind)
    t0 = time.time()
    if fn is None:
        log.warning("unknown request kind %r (id %s), skipping", kind, req_id)
        _write_done(req_id, False, error="unknown kind %r" % (kind,))
        return False'''
NEW2 = '''def _process_one(req):
    kind = req.get("kind")
    req_id = req.get("id") or os.path.splitext(
        os.path.basename(req.get("_file", "x.json")))[0]
    # VIDEOBOT_WORKERS_NOV30: claim the request file atomically so the
    # other worker never renders the same request. Claimed files do not
    # end with .json, so _list_requests never shows them again.
    _file = req.get("_file")
    if _file and _file.endswith(".json"):
        claimed = _file + ".claimed.%d" % os.getpid()
        try:
            os.replace(_file, claimed)
        except OSError:
            return False  # another worker claimed it first
        try:
            os.utime(claimed)  # fresh mtime: a re-queued stale claim
        except Exception:  # must not look stale to the other worker
            pass
        req["_file"] = claimed
    fn = _RENDERERS.get(kind)
    t0 = time.time()
    if fn is None:
        log.warning("unknown request kind %r (id %s), skipping", kind, req_id)
        _write_done(req_id, False, error="unknown kind %r" % (kind,))
        try:
            os.remove(req["_file"])
        except Exception:
            pass
        return False'''

OLD3 = '''    once = "--once" in sys.argv
    log.info("videobot started (pid %d). bases=%s queue=%s out=%s",
             os.getpid(), BASES_DIR, QUEUE_DIR, OUT_DIR)'''
NEW3 = '''    once = "--once" in sys.argv
    worker_id = 0
    for _a in sys.argv[1:]:
        if _a.startswith("--worker="):
            try:
                worker_id = int(_a.split("=", 1)[1])
            except ValueError:
                worker_id = 0
    log.info("videobot started (pid %d worker %d). bases=%s queue=%s out=%s",
             os.getpid(), worker_id, BASES_DIR, QUEUE_DIR, OUT_DIR)'''

OLD4 = '''            if now - last_prune >= 60:
                _prune_bases()
                _refresh_champ_bases()
                last_prune = now'''
NEW4 = '''            if now - last_prune >= 60:
                if worker_id == 0:
                    _prune_bases()
                    _refresh_champ_bases()
                last_prune = now'''

EDITS = [(OLD1, NEW1, "E1"), (OLD2, NEW2, "E2"),
         (OLD3, NEW3, "E3"), (OLD4, NEW4, "E4")]


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "videobot.py"
    with open(path, encoding="utf-8") as f:
        src = f.read()
    if MARKER in src:
        print(f"{MARKER} already applied - nothing to do.")
        return 0
    if "VIDEOBOT_CHAMPFAST_NOV30" not in src:
        print("FAILED: VIDEOBOT_CHAMPFAST_NOV30 not found - apply CHAMPFAST first.")
        return 1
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
