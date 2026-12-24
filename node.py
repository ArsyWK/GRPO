import random
from typing import Iterator


def relink(order: list) -> list:
    """Point prev/next along `order` (first node has prev=None, last has next=None)."""
    for b in order:
        b.prev = b.next = None
    for a, b in zip(order, order[1:]):
        a.next, b.prev = b, a
    return order


def shuffle_nodes(sb, rng: random.Random, only_built: bool = False) -> list:
    """Random order of the town's buildings, linked into a chain.
    Pass a SEEDED rng (random.Random(seed)), not the global `random`, so that the
    episodes of one GRPO group stay comparable."""
    order = [b for b in sb.buildings() if b.built or not only_built]
    rng.shuffle(order)
    return relink(order)


def walk(head) -> Iterator:
    """Follow .next pointers from `head`. Stops if the chain loops back on itself."""
    seen: set[int] = set()
    while head is not None and head.id not in seen:
        seen.add(head.id)
        yield head
        head = head.next


def describe(b) -> dict:
    return {
        "id": b.id,
        "code": b.CODE,
        "built": b.built,
        "progress": round(b.progress, 2),
        "worker": getattr(b.worker, "name", None),
        "residents": [getattr(r, "name", "?") for r in b.residents],
        "prev": b.prev.id if b.prev else None,
        "next": b.next.id if b.next else None,
    }


def snapshot(sb) -> list[dict]:
    return [describe(b) for b in sb.buildings()]


def chain_text(head) -> str:
    return " -> ".join(f"#{b.id} {b.CODE}" for b in walk(head)) or "(empty)"


def print_snapshot(sb, title: str = "") -> None:
    print(f"--- nodes {title}".rstrip() + f" ({len(sb.buildings())} buildings, "
          f"{sb.free_space()} free) ---")
    for d in snapshot(sb):
        link = f"prev={'#' + str(d['prev']) if d['prev'] else '-'} " \
               f"next={'#' + str(d['next']) if d['next'] else '-'}"
        print(f"#{d['id']:<3} {d['code']:<12} built={str(d['built']):<5} "
              f"progress={d['progress']:.2f} worker={d['worker'] or '-':<10} "
              f"residents={d['residents']} {link}")