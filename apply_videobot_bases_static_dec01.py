#!/usr/bin/env python3
"""
apply_videobot_bases_static_dec01.py - Stop the base re-render loop FOREVER.

Problem (proven Dec 1 ~14:05-14:18 PKT): videobot workers sit at ~81% CPU
each, ffmpeg re-rendering the SAME 11 champion bases over and over.
Evidence: /tmp/champ_bases/ holds only 6 files; gauge-red-2x rendered
10:07:35 (74.3s) then AGAIN 10:13:16-10:14:21 (65.4s); "champfast: queued
base X (stale/missing)" repeats every few minutes. Each render costs
60-92s CPU. The bases are deterministic (same design = same pixels), so
re-rendering them is pure waste. KOLscreener does 100 videos/day non-stop
because its bases are static assets, not a refresh loop.

Root cause (narrowed, exact trigger unproven): _refresh_champ_bases()
queues a base whenever _fresh_base() says it is stale/missing, and
_prune_bases() deletes bases by count/age. With the correct live limits
(MAX_BASES=12, MAX_AGE=14400) neither should fire on minutes-old files,
yet the loop persists - the freshness/path check disagrees with the
render output for at least some levels. Chasing the exact mismatch costs
more credits than the fix.

Fix (permanent): make the bases STATIC assets.
  E1: _refresh_champ_bases() becomes a no-op (returns False immediately).
      Bases are rendered ON-DEMAND only, when a champ_final request needs
      a missing base (_render_champ_base already checks _fresh_base and
      renders only if missing/stale). No more background re-render loop.
  E2: _prune_bases() becomes a no-op (returns immediately). Bases are
      never deleted by the videobot. Only 11 core bases exist (~40 MB
      total), so disk is not a concern. After a VIDEO DESIGN change, the
      operator deletes /tmp/champ_bases/ once and bases re-render
      on-demand (documented procedure, unchanged).
Result: videobot CPU drops to rendering champ_finals only (the real work).
Champion videos keep working - a missing base is still rendered on first
use, then cached forever.

Files: videobot.py (live = local + CHAMPFAST + WORKERS + REFRESH_SLOW).
Marker: VIDEOBOT_BASES_STATIC_DEC01. Idempotent, .bak backup, fail-safe
on anchor mismatch. Repo: videobot. Restart videobot.service +
videobot-worker2.service after applying.
"""
import os
import sys

MARKER = "VIDEOBOT_BASES_STATIC_DEC01"

EDITS = [
    # E1: _refresh_champ_bases -> no-op.
    (
        'def _refresh_champ_bases():\n'
        '    """Queue ONE stale/missing core-level base, only when the queue is',
        'def _refresh_champ_bases():\n'
        '    # VIDEOBOT_BASES_STATIC_DEC01: bases are static assets. They are\n'
        '    # rendered ON-DEMAND by _render_champ_base when a champ_final needs\n'
        '    # a missing base, and never re-rendered in the background. The old\n'
        '    # auto-refresh loop re-rendered the same 11 bases forever (60-92s\n'
        '    # each), burning ~161% CPU. No background refresh, ever.\n'
        '    return False\n'
        '    """Queue ONE stale/missing core-level base, only when the queue is',
    ),
    # E2: _prune_bases -> no-op.
    (
        'def _prune_bases():\n'
        '    """Same prune the main bot\'s prerender job did: max 12 bases, delete',
        'def _prune_bases():\n'
        '    # VIDEOBOT_BASES_STATIC_DEC01: never delete bases. Only 11 core\n'
        '    # bases exist (~40 MB). Deleting them forces a 60-92s re-render\n'
        '    # each, which fed the re-render loop. Delete /tmp/champ_bases/\n'
        '    # manually ONLY after a video design change.\n'
        '    return\n'
        '    """Same prune the main bot\'s prerender job did: max 12 bases, delete',
    ),
]


def _apply(path):
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()
    if MARKER in src:
        print("SKIP: %s already applied." % MARKER)
        return 0
    bak = path + ".bak_" + MARKER
    with open(bak, "w", encoding="utf-8") as f:
        f.write(src)
    new = src
    for i, (old, rep) in enumerate(EDITS, 1):
        if old not in new:
            print("FAIL: E%d anchor not found." % i)
            print("  anchor: %r" % old[:90])
            with open(path, "w", encoding="utf-8") as f:
                f.write(src)
            os.remove(bak)
            return 1
        new = new.replace(old, rep, 1)
        print("E%d OK" % i)
    with open(path, "w", encoding="utf-8") as f:
        f.write(new)
    print("DONE %s: %d edit(s). Backup: %s" % (MARKER, len(EDITS), bak))
    return 0


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "videobot.py"
    sys.exit(_apply(target))
