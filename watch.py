"""
watch.py  --  CLIENT SIDE

Live view of the Mayor's training on the server (Server-Sent Events from GET /events).
Standalone:   python watch.py --server http://100.x.y.z:8000 [--acts]
Or embedded:  sim_client.py --watch
"""
import argparse
import json
import os
import time

import httpx

BARS = "▁▂▃▄▅▆▇█"


def spark(vals: list[float]) -> str:
    if not vals:
        return ""
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    return "".join(BARS[int((v - lo) / span * (len(BARS) - 1))] for v in vals)


def fmt(ev: dict) -> str | None:
    t = time.strftime("%H:%M:%S", time.localtime(ev["ts"]))
    k = ev["type"]
    if k == "server_ready":
        return f"{t} SERVER   ready, model={ev['model']} v{ev['version']}"
    if k == "episode_start":
        return f"{t} EP+      {ev['episode_id'][:6]} group={ev['group_id']} v{ev['version']} {'train' if ev['train'] else 'eval'}"
    if k == "act":
        flag = "" if ev["valid"] else "  [INVALID]"
        return (f"{t} ACT      {ev['episode_id'][:6]} turn {ev['turn']:>3} -> {ev['build']}{flag}  "
                f"({ev['latency']:.1f}s)\n             raw: {ev['completion'][:140]!r}")
    if k == "episode_end":
        parts = " ".join(f"{n}={v:+.2f}" for n, v in ev["breakdown"].items())
        return f"{t} EP-      {ev['episode_id'][:6]} reward={ev['reward']:+.3f}  [{parts}]  turns={ev['turns']}"
    if k == "train_start":
        return (f"{t} TRAIN >  v{ev['version']}: {ev['n_samples']} samples / {ev['n_tokens']} tokens, "
                f"reward mean={ev['reward_mean']:+.3f} std={ev['reward_std']:.3f}")
    if k == "train_progress":
        return f"{t} TRAIN .  {ev['done']}/{ev['total']}  loss={ev['loss']:+.4f}"
    if k == "train_end":
        return (f"{t} TRAIN ✓  -> v{ev['version']}  loss={ev['loss']:+.4f} grad={ev['grad_norm']:.2f} "
                f"{ev['seconds']:.0f}s\n             reward/iter {spark(ev['history'])}  last={ev['reward_mean']:+.3f}")
    if k == "skip_update":
        return f"{t} SKIP     {ev['reason']} (reward mean={ev['reward_mean']:+.3f})"
    if k == "stale_dropped":
        return f"{t} STALE    episode {ev['episode_id'][:6]} from v{ev['episode_version']} (now v{ev['current']})"
    if k == "checkpoint":
        return f"{t} SAVED    {ev['path']}"
    return f"{t} {k} {ev}"


def watch(url: str, token: str = "", replay: int = 30, acts: bool = False, stop=None) -> None:
    """Blocks, printing events. Reconnects automatically. `stop` is an optional threading.Event."""
    types = "" if acts else ",".join(
        ["server_ready", "episode_start", "episode_end", "train_start", "train_progress",
         "train_end", "skip_update", "stale_dropped", "checkpoint"])
    headers = {"x-token": token} if token else {}
    while not (stop and stop.is_set()):
        try:
            with httpx.stream("GET", f"{url.rstrip('/')}/events", headers=headers,
                              params={"replay": replay, "types": types},
                              timeout=httpx.Timeout(None, connect=10.0)) as r:
                r.raise_for_status()
                for line in r.iter_lines():
                    if stop and stop.is_set():
                        return
                    if line.startswith("data:"):
                        out = fmt(json.loads(line[5:]))
                        if out:
                            print(out, flush=True)
        except Exception as e:                                  # network blip, server restart...
            print(f"[watch] connection lost ({e!r}), retrying in 3s", flush=True)
            time.sleep(3)
        replay = 0                                              # don't replay history after a reconnect


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default=os.getenv("MAYOR_URL", "http://127.0.0.1:8000"))
    ap.add_argument("--token", default=os.getenv("MAYOR_TOKEN", ""))
    ap.add_argument("--replay", type=int, default=30)
    ap.add_argument("--acts", action="store_true", help="also show every Mayor decision (noisy)")
    a = ap.parse_args()
    try:
        watch(a.server, a.token, a.replay, a.acts)
    except KeyboardInterrupt:
        pass