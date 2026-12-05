#!/usr/bin/env python3
"""VIDEOBOT_REFRESH_SLOW_DEC01: stop videobot eating 2 cores on base re-renders.

Problem (user, 2026-12-01): bot very slow - X alerts late, dropped calls
10-15s. VPS proof (ps aux, 2026-12-01 07:47 CET): videobot worker 0 at
89.8% CPU, worker 1 at 88.0% CPU, sustained since their 06:20 start
(~78 min CPU each over ~87 min wall), plus 2 ffmpeg base renders running
at the same time. Main bot at 81.6% CPU. Memory fine (3G/23G). Channels
were already cut (100 removed Nov 30, more Dec 1) - the load is NOT from
channels, it is videobot.

Root cause: champ bases are DETERMINISTIC renders (same level always
renders the same base), but PRERENDER_MAX_AGE = 1800 (30 min) makes
every base "stale" after 30 min. Then _prune_bases() DELETES it and
_refresh_champ_bases() re-queues it, so all 11 core bases are re-rendered
every 30 min, forever - 1 base queued per 60s, each render 30-98s of CPU
(trio ~98.6s). Both workers + ffmpeg never idle. The main bot starves.

Fix (videobot only, no main-bot change):
E1: PRERENDER_MAX_AGE 1800 -> 14400 (4h). A 4h-old base is pixel-identical
    to a fresh one. Re-renders drop 8x. _fresh_base() and _prune_bases()
    both use this constant, so one change fixes both. _render_champ_base()
    already returns early when the base is fresh, so main-bot prerender
    requests for an existing base also become cheap no-ops.
E2: refresh cycle 60s -> 180s (separate last_refresh timer, prune stays
    60s). After a restart with empty bases, at most 1 base per 3 min is
    queued, so the workers are never flooded. Champ finals (priority 1)
    still jump ahead of bases, so finals never wait.
E1b/E1c: docstrings updated to 4h so the next reader is not misled.

Note: if a video DESIGN changes, old bases now persist up to 4h. After a
design change, delete /tmp/champ_bases/ once (or restart videobot after
clearing it) to force fresh renders.

Idempotent: marker VIDEOBOT_REFRESH_SLOW_DEC01. GitHub code, repo videobot.
"""
import sys

MARKER = "VIDEOBOT_REFRESH_SLOW_DEC01"

OLD1 = "PRERENDER_MAX_AGE = 1800  # 30 min"
NEW1 = ("PRERENDER_MAX_AGE = 14400  # VIDEOBOT_REFRESH_SLOW_DEC01: 4h - "
        "bases are deterministic, no need to re-render every 30 min")

OLD1B = """    anything older than 30 min. Cheap file listing, runs every 60s.\"\"\""""
NEW1B = """    anything older than 4h. Cheap file listing, runs every 60s.\"\"\""""

OLD1C = "bases stay fresh 30 min, so steady state is ~1 render per few min."
NEW1C = "bases stay fresh 4h, so steady state is ~1 render per few hours."

OLD2 = """    last_prune = 0.0
    while True:"""
NEW2 = """    last_prune = 0.0
    last_refresh = 0.0  # VIDEOBOT_REFRESH_SLOW_DEC01: refresh throttled separately
    while True:"""

OLD3 = """            if now - last_prune >= 60:
                if worker_id == 0:
                    _prune_bases()
                    _refresh_champ_bases()
                last_prune = now"""
NEW3 = """            if now - last_prune >= 60:
                if worker_id == 0:
                    _prune_bases()
                last_prune = now
            if worker_id == 0 and now - last_refresh >= 180:
                _refresh_champ_bases()
                last_refresh = now"""

EDITS = [(OLD1, NEW1, "E1"), (OLD1B, NEW1B, "E1b"), (OLD1C, NEW1C, "E1c"),
         (OLD2, NEW2, "E2"), (OLD3, NEW3, "E3")]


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
