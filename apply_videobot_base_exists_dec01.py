#!/usr/bin/env python3
"""
apply_videobot_base_exists_dec01.py - A base file that exists is good, forever.

Problem (proven Dec 1 ~14:51 PKT): the VIDEOBOT_BASES_STATIC_DEC01 patch
stopped the background refresh/prune loop, but workers STILL sit at
57%+55% CPU and ffmpeg STILL renders bases on-demand (rocket-20x at
10:32, trio-orbit-green-50x at 10:51). The trio-50x file EXISTED in
/tmp/champ_bases/ at 10:15, yet _render_champ_base re-rendered it at
10:51. So _fresh_base() keeps returning False for files that exist -
the age/path check disagrees with the render output. Every champ_final
for that level then pays a 60-92s re-render. The static patch fixed the
background loop but not this on-demand re-render.

Fix: in _render_champ_base, replace the _fresh_base() age check with a
plain existence check. Bases are deterministic (same design = same
pixels), so a file that exists is a valid cache hit, forever. No age
expiry, no re-render. If the file is genuinely missing, it renders once
(on-demand) and is then cached forever. After a VIDEO DESIGN change,
delete /tmp/champ_bases/ once to force fresh renders (unchanged
procedure).

Files: videobot.py (live = local + CHAMPFAST + WORKERS + REFRESH_SLOW +
BASES_STATIC). Requires VIDEOBOT_BASES_STATIC_DEC01 already applied
(the _refresh/_prune no-ops); the patch is still safe without it.
Marker: VIDEOBOT_BASE_EXISTS_DEC01. Idempotent, .bak backup, fail-safe
on anchor mismatch. Repo: videobot. Restart videobot.service +
videobot-worker2.service after applying.
"""
import os
import sys

MARKER = "VIDEOBOT_BASE_EXISTS_DEC01"

OLD = (
    "    if _fresh_base(base_path):\n"
    "        return base_path  # already fresh, nothing to do"
)
NEW = (
    "    # VIDEOBOT_BASE_EXISTS_DEC01: a base file that exists is good,\n"
    "    # forever. Bases are deterministic (same design = same pixels).\n"
    "    # The old _fresh_base() age check kept returning False for files\n"
    "    # that exist, forcing a 60-92s re-render on every champ_final.\n"
    "    # Existence alone is the cache hit now; no age expiry.\n"
    "    if base_path and os.path.exists(base_path):\n"
    "        return base_path  # already rendered, nothing to do"
)


def _apply(path):
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()
    if MARKER in src:
        print("SKIP: %s already applied." % MARKER)
        return 0
    if OLD not in src:
        print("FAIL: anchor not found in %s" % path)
        return 1
    bak = path + ".bak_" + MARKER
    with open(bak, "w", encoding="utf-8") as f:
        f.write(src)
    new = src.replace(OLD, NEW, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(new)
    print("E1 OK")
    print("DONE %s: 1 edit(s). Backup: %s" % (MARKER, bak))
    return 0


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "videobot.py"
    sys.exit(_apply(target))
