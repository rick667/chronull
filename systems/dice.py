from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Iterable


_SUPPORTED_SIDES = (4, 6, 8, 10, 12, 20)


@dataclass(frozen=True, slots=True)
class DiceSpec:
    sides: int
    count: int = 1


@dataclass(frozen=True, slots=True)
class DiceRollResult:
    # Base roll
    die_sides: int
    rolls: tuple[int, ...]

    # Modifiers
    add: int
    subtract: int
    random_delta: int

    # Totals
    base_total: int
    total: int

    # Extra dice breakdown (optional)
    extra_rolls: tuple[tuple[int, tuple[int, ...]], ...]  # (sides, rolls)

    # Visual cue
    over_max: bool


class DiceRoller:
    """Generic dice roller.

    Supports common polyhedral dice and a few modifier types.

    Modifiers supported:
    - add/subtract: constant modifiers
    - random_adjust: optional random delta
      - int N => randint(-N, +N)
      - (lo, hi) => randint(lo, hi)
    - extra_dice: extra DiceSpec items rolled and added to total
    """

    def __init__(self, *, rng: random.Random | None = None):
        self._rng = rng or random.Random()

    def roll(
        self,
        *,
        sides: int = 20,
        count: int = 1,
        add: int = 0,
        subtract: int = 0,
        random_adjust: int | tuple[int, int] | None = None,
        extra_dice: Iterable[DiceSpec] | None = None,
        allow_any_sides: bool = True,
    ) -> DiceRollResult:
        sides = int(sides)
        count = max(1, int(count))

        if not allow_any_sides and sides not in _SUPPORTED_SIDES:
            raise ValueError(f"Unsupported die: d{sides}. Supported: {_SUPPORTED_SIDES}")

        rolls = tuple(self._rng.randint(1, sides) for _ in range(count))
        base_total = int(sum(rolls))

        extra_breakdown: list[tuple[int, tuple[int, ...]]] = []
        extra_total = 0
        if extra_dice:
            for spec in extra_dice:
                s = int(spec.sides)
                c = max(1, int(spec.count))
                if (not allow_any_sides) and s not in _SUPPORTED_SIDES:
                    raise ValueError(f"Unsupported extra die: d{s}. Supported: {_SUPPORTED_SIDES}")
                rs = tuple(self._rng.randint(1, s) for _ in range(c))
                extra_breakdown.append((s, rs))
                extra_total += int(sum(rs))

        random_delta = 0
        if random_adjust is not None:
            if isinstance(random_adjust, int):
                n = abs(int(random_adjust))
                random_delta = int(self._rng.randint(-n, n))
            else:
                lo, hi = int(random_adjust[0]), int(random_adjust[1])
                if lo > hi:
                    lo, hi = hi, lo
                random_delta = int(self._rng.randint(lo, hi))

        add = int(add)
        subtract = int(subtract)
        modifier_total = add - subtract + random_delta

        total = base_total + extra_total + modifier_total

        # Spec requirement: flash when (final result) > (maximum number of the die).
        # Interpret "maximum" as the base die sides (d20 => 20), not sum across multiple dice.
        over_max = total > sides

        return DiceRollResult(
            die_sides=sides,
            rolls=rolls,
            add=add,
            subtract=subtract,
            random_delta=random_delta,
            base_total=base_total + extra_total,
            total=total,
            extra_rolls=tuple(extra_breakdown),
            over_max=bool(over_max),
        )
