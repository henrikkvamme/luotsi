"""When to speak. The instruction is computed for every frame; a person hears a few.

The direction to walk is relative to the head, so it changes whenever the wearer looks
around, and a keyframe match that wobbles makes it change more. Spoken every second that
is noise. The stereo ping already follows the bearing continuously. Speech is for the
moments that matter: a new instruction that has held for a moment, a reminder now and
then, a hazard once, and arrival once.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

TITLES = {
    "arrow_up": "Straight ahead",
    "arrow_left": "Turn left",
    "arrow_right": "Turn right",
    "turn_around": "Turn around",
    "stairs": "Follow the stairs",
}


@dataclass
class Announcer:
    settle: int = 2
    """Frames in a row an instruction must hold before it replaces the current one."""
    remind_s: float = 10.0
    """Repeat the current instruction after this long without speaking."""
    hazard_s: float = 20.0
    """Do not warn about the same kind of hazard more often than this."""
    leave_m: float = 4.0
    """Once arrived, stay arrived until the wearer is this far from the goal again."""
    current: str | None = None
    candidate: str | None = None
    seen: int = 0
    spoke_at: float = -1e9
    arrived: bool = False
    warned: dict[str, float] = field(default_factory=dict)

    def update(self, guidance: Mapping[str, Any], t: float) -> dict[str, Any]:
        """One frame's guidance in, the same with a steady card, `say` and `speak` out.

        `speak` is true when the phone should say `say` now. The card shows the settled
        instruction with the live distance; `relativeBearing` is passed through untouched.
        """
        out = dict(guidance)
        card = dict(guidance["card"])
        remaining = float(guidance["remainingMetres"])

        blocked = guidance.get("blockedMetres") is not None and not guidance["arrived"]
        if blocked or self.blocked:
            # Someone stands in the way: say so once, and say once when the way is free again.
            first, self.blocked = blocked and not self.blocked, blocked
            if blocked:
                card.update(heading="Wait", meta="Someone is in the way")
                out.update(card=card, say="Wait. Someone is in the way.", speak=first)
                if first:
                    self.spoke_at = t
                return out
            out.update(
                say=f"The way is clear. {TITLES.get(card['icon'], card['heading'])}. {card['meta']}.",
                speak=True,
            )
            self.spoke_at = t
            self.current, self.candidate, self.seen = card["icon"], card["icon"], self.settle
            card.update(heading=TITLES.get(card["icon"], card["heading"]))
            out.update(card=card)
            return out

        if guidance["arrived"] or (self.arrived and remaining <= self.leave_m):
            first = not self.arrived
            self.arrived = True
            self.current = self.candidate = None
            self.seen = 0
            label = card["heading"] if guidance["arrived"] else self.goal
            self.goal = label
            out.update(
                arrived=True,
                card={"heading": label, "icon": "check", "image": None, "meta": "You are here"},
                say=f"You have arrived: {label}.",
                speak=first,
            )
            if first:
                self.spoke_at = t
            return out
        self.arrived = False

        # "Follow the stairs" is an instruction of its own, with the arrow that points ahead.
        icon = "stairs" if guidance.get("onStairs") else card["icon"]
        if icon == self.candidate:
            self.seen += 1
        else:
            self.candidate, self.seen = icon, 1
        changed = False
        if self.current is None or (icon != self.current and self.seen >= self.settle):
            changed = self.current != icon
            self.current = icon

        new_hazards = [
            hazard
            for hazard in guidance["hazards"]
            if t - self.warned.get(hazard, -1e9) >= self.hazard_s
        ]
        speak = changed or bool(new_hazards) or t - self.spoke_at >= self.remind_s
        title = TITLES.get(self.current, card["heading"])
        card.update(heading=title, icon="arrow_up" if self.current == "stairs" else self.current)
        warning = "".join(f" Careful: {hazard} ahead." for hazard in new_hazards)
        out.update(card=card, say=f"{title}. {card['meta']}.{warning}", speak=speak)
        if speak:
            self.spoke_at = t
            for hazard in new_hazards:
                self.warned[hazard] = t
        return out

    goal: str = "your destination"
    blocked: bool = False
