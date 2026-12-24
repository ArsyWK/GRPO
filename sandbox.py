from dataclasses import dataclass
from typing import Literal, Optional

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from Event import Event
from Building_Type import Building, Shell, BUILDING_CLASSES


STRESS_THRESHOLD = 60
MAX_BUILDS_PER_TURN = 3

class Resource:
    GOODS:int=0
    FOOD:int = 0
    SHIRT:int = 0
    COTTON:int = 0
    WOOD:int =0
    REPUTATION:int =0


class Sandbox:
    def __init__(self, space: int, max_citizen: int):
        self.space: list[Optional[Building]] = [None] * space
        self.max_citizen = max_citizen
        self.citizens: list["Citizen"] = []
        self.complain_box: list[str] = []
        self.woods,cotton,shirt= 0
        self.event_list:list[Event] =[]


    def free_space(self) -> int:
        return self.space.count(None)

    def buildings(self) -> list[Building]:
        return [b for b in self.space if b is not None]

    def built_count(self, cls) -> int:
        return sum(1 for b in self.buildings() if b.built and type(b) is cls)

    def pending_count(self, cls) -> int:
        return sum(1 for b in self.buildings() if not b.built and type(b) is cls)

    def homeless(self) -> int:
        return sum(c.home is None for c in self.citizens)

    def tick_fire(self):
        for build in self.buildings():
            if build.built:
                build.fire+=build.FIRERATE_PER_MIN / 60



    def unmet_demands(self) -> list[tuple[str, int, int, float]]:
        out = []
        for code, cls in BUILDING_CLASSES.items():
            if cls.DEMAND_MIN and self.built_count(cls) < cls.DEMAND_MIN:
                out.append((code, self.built_count(cls), cls.DEMAND_MIN, cls.UNMET_PENALTY))
        return out

    @property
    def stress(self) -> float:
        if not self.citizens:
            return 0.0
        homeless = 100.0 * self.homeless() / len(self.citizens)
        penalty = sum(p for *_, p in self.unmet_demands())
        relief = sum(b.STRESS_RELIEF for b in self.buildings() if b.built)
        return max(0.0, min(100.0, homeless + penalty - relief))

    def stress_state(self) -> Literal["stress", "not_stress"]:
        return "stress" if self.stress >= STRESS_THRESHOLD else "not_stress"

    def add_citizen(self, c: "Citizen") -> None:
        if len(self.citizens) < self.max_citizen:
            self.citizens.append(c)

    def place(self, kind: str) -> Optional[Building]:
        if None not in self.space:
            return None
        building = BUILDING_CLASSES[kind]()
        self.space[self.space.index(None)] = building
        return building


    def tick(self) -> None:
        for c in self.citizens:
            if c.home is None:
                shell = next((b for b in self.buildings()
                              if isinstance(b, Shell) and b.free_housing() > 0), None)
                if shell:
                    shell.residents.append(c)
                    c.home = shell
            if c.site is None:
                sites = [b for b in self.buildings() if b.needs_worker()]
                sites.sort(key=lambda b: not isinstance(b, Shell))   # Shells first
                if sites:
                    sites[0].worker, c.site = c, sites[0]
            c.work_step()



class Citizen:
    """Client-side agent. `model_ai` is optional: without it the citizen is purely mechanical."""

    def __init__(self, env: Sandbox, name: str, partner_name: str, model_ai=None):
        self.env = env
        self.name = name
        self.agent_partner = partner_name
        self.home: Optional[Shell] = None
        self.site: Optional[Building] = None
        self.chain = None
        if model_ai is not None:
            prompt = ChatPromptTemplate.from_messages([
                ("system", "You are a citizen of the town named {name}. Current status: {status}. "
                           "Personality: {personality}. Write a 1-sentence message to {partner_name}"),
                ("human", "{raw_input}"),
            ])
            self.chain = prompt | model_ai | StrOutputParser()
        self.env.add_citizen(self)

    def work_step(self) -> None:
        site = self.site
        if site is None or site.built:
            return
        if site.compute_step():
            site.built = True
            if not site.NEEDS_WORKER:
                site.worker, self.site = None, None

    def react(self) -> dict:
        stress_level = self.env.stress_state()
        unmet = self.env.unmet_demands()
        if self.home is None:
            personality = "Desperate, angry, demanding shelter from the mayor"
            base_message = f"I have no home, {self.agent_partner}"
            self.env.complain_box.append(f"{self.name}: I have no home!")
        elif unmet:
            code, have, need, _ = unmet[0]
            personality = "Anxious and impatient"
            base_message = f"The town lacks {code}s ({have}/{need}), {self.agent_partner}"
            self.env.complain_box.append(f"{self.name}: we need more {code}s!")
        else:
            personality = "calm"
            base_message = f"Glad to have a roof and a full town, {self.agent_partner}"
        styled = self.chain.invoke({
            "name": self.name, "status": stress_level, "personality": personality,
            "partner_name": self.agent_partner, "raw_input": base_message,
        })
        return {"sender": self.name, "messages": f"{self.name}[{stress_level}]: {styled}"}


def rules_text() -> str:
    """Domain description sent to the server, which wraps it in the Mayor's system prompt."""
    return ("Shell gives homes (2 people each). Every other kind supplies the town; each finished "
            "one lowers stress. Space is limited, construction takes work steps, and citizens "
            "without a home raise stress.")


def build_observation(sb: Sandbox) -> str:
    complaints = list(sb.complain_box)
    sb.complain_box.clear()
    pending = [str(b) for b in sb.buildings() if not b.built]
    housing_left = sum(b.free_housing() for b in sb.buildings() if isinstance(b, Shell))
    demand_lines = [
        f"- {code}: built {have}/{need}, under construction "
        f"{sb.pending_count(BUILDING_CLASSES[code])}, missing it adds {pen:.0f} stress"
        for code, have, need, pen in sb.unmet_demands()
    ] or ["- all demands met"]
    return (
        f"Town stress: {sb.stress:.0f}/100.\n"
        f"Citizens: {len(sb.citizens)}, homeless: {sb.homeless()}. "
        f"Free housing slots: {housing_left}. Free space: {sb.free_space()}.\n"
        f"Shells under construction: {sb.pending_count(Shell)}. "
        f"All buildings under construction: {pending or 'none'}.\n"
        "Unmet town demands:\n" + "\n".join(demand_lines) + "\n"
        "Citizen complaints:\n" + ("\n".join(complaints) or "(none)")
    )


def apply_action(sb: Sandbox, builds: list[str]) -> tuple[list[str], int]:
    """Execute the Mayor's build orders. Returns (result lines, number of wasted orders)."""
    results, wasted = [], 0
    for kind in builds[:MAX_BUILDS_PER_TURN]:
        if kind not in BUILDING_CLASSES:
            wasted += 1
            continue
        b = sb.place(kind)
        if b is None:
            wasted += 1
            results.append("No space left.")
            break
        results.append(f"{b} ordered (needs {b.ARRAY_COST} work steps). Free space: {sb.free_space()}.")
    return results, wasted


@dataclass
class EpisodeStats:
    ticks: int = 0
    turns: int = 0
    stress_sum: float = 0.0
    invalid: int = 0          # unparsable / illegal Mayor replies
    wasted: int = 0           # orders with no free space
    complete: bool = False
    end_t: int = 0


def episode_reward(s: EpisodeStats, max_sim_sec: int) -> tuple[float, dict]:
    """
    Episode return the server uses for GRPO. Every term is bounded so no one term dominates.
      stress   : -(time-averaged stress)/100          in [-1, 0]   (already contains homeless %)
      complete : +1 if every demand is met and nobody is homeless
      speed    : up to +0.5 for finishing early
      invalid  : -0.05 per malformed reply   (teaches the JSON format)
      wasted   : -0.02 per order with no space left
    """
    mean_stress = s.stress_sum / max(1, s.ticks)
    parts = {
        "stress": -mean_stress / 100.0,
        "complete": 1.0 if s.complete else 0.0,
        "speed": 0.5 * (1.0 - s.end_t / max_sim_sec) if s.complete else 0.0,
        "invalid": -0.05 * s.invalid,
        "wasted": -0.02 * s.wasted,
    }
    return sum(parts.values()), parts