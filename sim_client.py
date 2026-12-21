import argparse
import os
import random
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass

import httpx

from Building_Type import BUILDING_CLASSES
from sandbox import (Citizen, EpisodeStats, Sandbox, apply_action, build_observation,
                     episode_reward, rules_text)
from watch import watch

MAYOR_EVERY_SEC = 60          # mayor decides once per simulated minute
MAX_IDLE_TURNS = 10           # stop after this many mayor turns with no build


@dataclass
class Scenario:
    space: int
    max_spawn: int
    spawn_every: int


def make_scenario(seed: int) -> Scenario:
    """Same seed -> same scenario, so every episode in a GRPO group is directly comparable."""
    r = random.Random(seed)
    return Scenario(space=r.randint(30, 50), max_spawn=r.randint(10, 20),
                    spawn_every=r.choice([120, 180, 240]))


class MayorAPI:
    def __init__(self, url: str, token: str = ""):
        self.c = httpx.Client(base_url=url.rstrip("/"), # remove last "/" element so we dont get double "/"
                              headers={"x-token": token} if token else {}, # headers is token else empty dict
                              timeout=httpx.Timeout(None, connect=10.0))   # finish blocks during training
        #it can be called as c.base_url,c.headers, etc like class

    def _post(self, path: str, body: dict) -> dict:
        r = self.c.post(path, json=body)
        r.raise_for_status() #returning a response
        return r.json()

    def start(self, **body) -> dict:
        return self._post("/episodes/start", body)

    def act(self, eid: str, observation: str) -> dict:
        return self._post(f"/episodes/{eid}/act", {"observation": observation})

    def finish(self, eid: str, reward: float, breakdown: dict, stats: dict) -> dict:
        return self._post(f"/episodes/{eid}/finish",
                          {"reward": reward, "breakdown": breakdown, "stats": stats})


def run_episode(api: MayorAPI, seed: int, group_id: str, group_size: int, train: bool,
                max_sim: int, verbose: bool = False, citizen_llm=None) -> dict:
    sc = make_scenario(seed)
    sb = Sandbox(space=sc.space, max_citizen=200)
    eid = api.start(kinds=list(BUILDING_CLASSES), rules=rules_text(), train=train,
                    group_id=group_id, group_size=group_size,
                    meta={"seed": seed, **asdict(sc)})["episode_id"]

    stats, spawned, t, idle, end_reason = EpisodeStats(), 0, 0, 0, ""
    announced: set[int] = set()

    while True:
        pending_any = any(not b.built for b in sb.buildings())#if any pending building exist

        if spawned >= sc.max_spawn and not pending_any:
            if not sb.unmet_demands() and sb.homeless() == 0:
                end_reason = "Town complete: all demands met, nobody homeless."
                break
            if sb.free_space() == 0:
                end_reason = "Town is full: no space left."
                break
            if idle >= MAX_IDLE_TURNS:
                end_reason = f"Mayor idle for {MAX_IDLE_TURNS} turns with unmet needs."
                break
        if t >= max_sim:
            end_reason = "Time limit reached."
            break

        if spawned < sc.max_spawn and t % sc.spawn_every == 0:
            spawned += 1
            Citizen(sb, f"citizen{spawned}", "mayor", citizen_llm)

        if t % MAYOR_EVERY_SEC == 0 and sb.citizens:
            if sb.homeless():
                sb.complain_box.append(f"{sb.homeless()} citizens have no home!")
            if citizen_llm is not None:
                print("   ", sb.citizens[-1].react()["messages"])
            obs = build_observation(sb)
            act = api.act(eid, obs)
            stats.turns += 1
            stats.invalid += 0 if act["valid"] else 1
            results, wasted = apply_action(sb, act["build"])
            stats.wasted += wasted
            idle = 0 if results else idle + 1
            if verbose:
                print(f"[{t // 60:3d}m] stress={sb.stress:3.0f} homeless={sb.homeless()} "
                      f"build={act['build']} valid={act['valid']} say: {act['message']}")

        sb.tick()
        stats.ticks += 1
        stats.stress_sum += sb.stress
        if verbose:
            for b in sb.buildings():
                if b.built and b.id not in announced:
                    announced.add(b.id)
                    print(f"[{t // 60:3d}m] BUILT {b} stress={sb.stress:.0f}")
        t += 1

    stats.complete = end_reason.startswith("Town complete")
    stats.end_t = t
    reward, parts = episode_reward(stats, max_sim)
    resp = api.finish(eid, reward, parts, {**asdict(stats), "end_reason": end_reason})
    return {"reward": reward, "parts": parts, "end_reason": end_reason,
            "stats": stats, "server": resp}


def main() -> None:
    #for cli
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default=os.getenv("MAYOR_URL", "http://127.0.0.1:8000"))
    ap.add_argument("--token", default=os.getenv("MAYOR_TOKEN", ""))
    ap.add_argument("--mode", choices=["train", "eval", "watch"], default="train")
    ap.add_argument("--iterations", type=int, default=100)
    ap.add_argument("--group-size", type=int, default=8, help="episodes per GRPO group")
    ap.add_argument("--max-sim-hours", type=float, default=2.0)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--watch", action="store_true", help="print the server's live event stream while running")
    ap.add_argument("--chatter", action="store_true", help="citizens talk via their own LLM (CITIZEN_LLM_URL)")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()
    max_sim = int(a.max_sim_hours * 3600)

    if a.mode == "watch":
        watch(a.server, a.token)
        return
    if a.watch:
        #run the watch function script, and ensure its running on background, but the process kills
        #when script closes, uses cpu threading
        #watch script used for
        threading.Thread(target=watch, args=(a.server, a.token), daemon=True).start()

    citizen_llm = None
    if a.chatter:
        from langchain_openai import ChatOpenAI
        citizen_llm = ChatOpenAI(model="qwen-instruct", api_key="none", temperature=0.7,
                                 base_url=os.getenv("CITIZEN_LLM_URL", "http://100.90.50.117:8002/v1"))

    api = MayorAPI(a.server, a.token)

    if a.mode == "eval":
        r = run_episode(api, a.seed, f"eval-{uuid.uuid4().hex[:4]}", 1, False, max_sim,
                        verbose=True, citizen_llm=citizen_llm)
        print(f"\nEVAL reward={r['reward']:+.3f} {r['parts']}\n{r['end_reason']}")
        return

    for it in range(a.iterations):
        seed = a.seed + it
        gid = f"s{seed}-{uuid.uuid4().hex[:4]}"
        with ThreadPoolExecutor(a.group_size) as ex:
            results = list(ex.map(
                lambda i: run_episode(api, seed, gid, a.group_size, True, max_sim,
                                      verbose=a.verbose and i == 0, citizen_llm=citizen_llm),
                range(a.group_size)))
        rewards = [r["reward"] for r in results]
        trained = next((r["server"] for r in results if r["server"].get("trained")), None)
        print(f"\n== iter {it:3d} seed={seed} reward mean={sum(rewards)/len(rewards):+.3f} "
              f"min={min(rewards):+.3f} max={max(rewards):+.3f} "
              f"complete={sum(r['stats'].complete for r in results)}/{len(results)} "
              f"invalid={sum(r['stats'].invalid for r in results)} "
              f"policy v{results[-1]['server'].get('version')} "
              f"{'(updated)' if trained else '(no update)'}")


if __name__ == "__main__":
    main()