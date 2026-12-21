from __future__ import annotations
import random
from enum import Enum
from typing import ClassVar, Optional


class Res(str, Enum):
    GOODS = "goods"
    FOOD = "food"
    SHIRT = "workshirt"


class Building:
    _next_id: ClassVar[int] = 1

    CODE: ClassVar[str] = "Building"
    ARRAY_COST: ClassVar[int] = 0
    NEEDS_WORKER: ClassVar[bool] = False
    STRESS_RELIEF: ClassVar[float] = 0.0
    DEMAND_MIN: ClassVar[int] = 0
    UNMET_PENALTY: ClassVar[float] = 0.0

    def __init__(self, built: bool = False) -> None:
        self.id = Building._next_id
        Building._next_id += 1
        self.built = built
        self.worker = None
        self.array = [random.randint(0, 999) for _ in range(self.ARRAY_COST)]
        self.cursor = 0
        self.prev: Optional[Building] = None
        self.next: Optional[Building] = None
        self.residents: list = []

    def compute_step(self) -> bool:
        """One insertion-sort step. True when the array is fully sorted."""
        if self.cursor < self.ARRAY_COST:
            arr, i = self.array, self.cursor
            key, j = arr[i], i - 1
            while j >= 0 and arr[j] > key:
                arr[j + 1] = arr[j]
                j -= 1
            arr[j + 1] = key
            self.cursor += 1
        return self.cursor >= self.ARRAY_COST

    @property
    def progress(self) -> float:
        return 1.0 if self.built else self.cursor / max(1, self.ARRAY_COST)

    def needs_worker(self) -> bool:
        if self.worker is not None:
            return False
        return True if not self.built else self.NEEDS_WORKER

    def __repr__(self) -> str:
        return f"{self.CODE}#{self.id}(built={self.built})"


class ProductionBuilding(Building):
    NEEDS_WORKER = True
    OUTPUT: ClassVar[Res]
    RATE_PER_MIN: ClassVar[float]
    INPUTS: ClassVar[dict] = {}

    def __init__(self, built: bool = False) -> None:
        super().__init__(built)
        self.acc = 0.0


class Farm(ProductionBuilding):
    CODE = "Farm"; ARRAY_COST = 10; OUTPUT = Res.GOODS; RATE_PER_MIN = 2.0
    STRESS_RELIEF = 2.0; DEMAND_MIN = 10; UNMET_PENALTY = 2.0


class Market(ProductionBuilding):
    CODE = "Market"; ARRAY_COST = 20; OUTPUT = Res.GOODS; RATE_PER_MIN = 10.0
    STRESS_RELIEF = 5.0; DEMAND_MIN = 4; UNMET_PENALTY = 3.0


class Fish(ProductionBuilding):
    CODE = "Fish"; ARRAY_COST = 8; OUTPUT = Res.FOOD; RATE_PER_MIN = 5.0
    STRESS_RELIEF = 5.0; DEMAND_MIN = 5; UNMET_PENALTY = 5.0


class Shirt(ProductionBuilding):
    CODE = "Shirt"; ARRAY_COST = 5; OUTPUT = Res.SHIRT; RATE_PER_MIN = 2.0
    INPUTS = {Res.GOODS: 5}
    STRESS_RELIEF = 2.0; DEMAND_MIN = 2; UNMET_PENALTY = 4.0





class Shell(Building):
    CODE = "Shell"; ARRAY_COST = 4; NEEDS_WORKER = False;STRESS_RELIEF = 10.0;UNMET_PENALTY = 20.0
    CAPACITY: ClassVar[int] = 5

    def free_housing(self) -> int:
        return self.CAPACITY - len(self.residents) if self.built else 0


class Townhall(Building):
    CODE = "Townhall"; ARRAY_COST = 0
    SPAWN_AMOUNT: ClassVar[int] = 2
    SPAWN_COOLDOWN_SEC: ClassVar[float] = 4 * 60

    def __init__(self) -> None:
        super().__init__(built=True)
        self.cooldown_left = 0.0

    def ready(self) -> bool:
        return self.cooldown_left <= 0.0


BUILDING_CLASSES: dict[str, type[Building]] = {
    "Farm": Farm, "Market": Market, "Fish": Fish, "Shirt": Shirt, "Shell": Shell,
}