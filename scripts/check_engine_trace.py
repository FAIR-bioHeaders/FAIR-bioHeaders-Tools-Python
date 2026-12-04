#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Check an engine-mode divergence trace (``BIOHEADERS_ENGINE_TRACE``).

    python scripts/check_engine_trace.py TRACE.jsonl

engine.yml runs it after the engine-mode suite. It prints how many runs took
the Python path, by reason (``fallback`` events: not divergences, since the
result is the Python path's), then every other event, and fails if there is
any: a ``python-accepted`` event is a real divergence (the engine rejected
what the Python reader accepts), and an ``unchecked`` event an engine
verdict the Python reader could not be run on (a stream over
``REPLAY_LIMIT`` whose header block was not kept). A missing or empty trace
passes.
"""

import json
import sys
from collections import Counter
from pathlib import Path


def check(path):
    """Return (fallback counts by command and reason, divergence events)."""
    path = Path(path)
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    events = [json.loads(line) for line in lines if line.strip()]
    fallbacks = Counter(
        (event.get("command"), event.get("reason"))
        for event in events
        if event.get("event") == "fallback"
    )
    divergences = [event for event in events if event.get("event") != "fallback"]
    return fallbacks, divergences


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: check_engine_trace.py TRACE.jsonl", file=sys.stderr)
        return 2
    fallbacks, divergences = check(argv[0])
    print(f"Python-path fallbacks: {sum(fallbacks.values())}")
    for (command, reason), count in sorted(fallbacks.items(), key=str):
        print(f"  {command} {reason}: {count}")
    if divergences:
        print(f"engine/Python divergences: {len(divergences)}")
        for event in divergences:
            print(json.dumps(event))
        return 1
    print("engine/Python divergences: 0")
    return 0


if __name__ == "__main__":
    sys.exit(main())
