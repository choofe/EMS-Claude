"""What happens and when: a list of report submissions in time order, before anything touches the database.

Rules kept here so the services accept the result: stops of one equipment never overlap, a session lies inside its
stop, nothing is later than the end of yesterday. A stop whose end would fall outside the history stays open."""
import random
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from app.core.jalali import BUSINESS_TZ
from demo.catalog import GROUPS

FILING_DELAY = timedelta(minutes=10)


@dataclass
class Action:
    at: datetime  # when the report is filed
    kind: str  # FAILURE | MONITORING | MATERIAL_REQUEST | TOPIC
    group: str
    equipment: str | None
    start: datetime
    end: datetime | None = None
    step: str | None = None  # FAILURE: INSTANT | NOTICE | OPEN | SESSION | RESTORE
    stop_started: datetime | None = None
    date_only: bool = False


def _work(day: date, rng: random.Random, earliest: datetime | None = None) -> tuple[datetime, datetime]:
    """A session on `day` inside operating hours, after `earliest`."""
    start = datetime.combine(day, time(8), BUSINESS_TZ) + timedelta(minutes=15 * rng.randrange(52))
    if earliest and start <= earliest:
        start = earliest + timedelta(minutes=15 * rng.randint(1, 4))
    return start, start + timedelta(minutes=rng.choice((30, 45, 60, 60, 90, 120, 180)))


def _count(rate: float, rng: random.Random) -> int:
    return int(rate) + (rng.random() < rate % 1)


def build(equipment: dict[str, list[str]], today: date, days: int, rng: random.Random) -> list[Action]:
    cutoff = datetime.combine(today, time(0), BUSINESS_TZ)
    forever = datetime.max.replace(tzinfo=BUSINESS_TZ)
    free_from: dict[str, datetime] = {}
    # a few equipment of each group fail far more often than the rest
    weights = {g: [6 if i < max(2, len(c) // 10) else 1 for i in range(len(c))] for g, c in equipment.items()}
    actions: list[Action] = []

    def add(kind, group, code, start, end, **extra):
        at = (end or start) + FILING_DELAY
        if at < cutoff:
            actions.append(Action(at, kind, group, code, start, end, **extra))
        return at < cutoff

    def failure(group: str, code: str, day: date) -> None:
        start, end = _work(day, rng)
        # the previous report of this equipment must be filed before this one starts
        busy_until = free_from.get(code)
        if (busy_until and start <= busy_until) or end + FILING_DELAY >= cutoff:
            return
        earlier = start - timedelta(minutes=30 * rng.randint(1, 6)) if rng.random() < 0.25 else None
        if earlier and (earlier.hour < 8 or (busy_until and earlier <= busy_until)):
            earlier = None
        shape = rng.random()
        if shape < 0.62:
            add("FAILURE", group, code, start, end, step="INSTANT", stop_started=earlier)
            free_from[code] = end + FILING_DELAY
            return
        if shape < 0.72:
            add("FAILURE", group, code, start, None, step="NOTICE")
            end = start
        else:
            add("FAILURE", group, code, start, end, step="OPEN", stop_started=earlier)
        free_from[code] = forever
        when = day
        sessions = rng.choice((0, 0, 1, 1, 2, 3, 4))
        for number in range(sessions + 1):
            when += timedelta(days=rng.choice((0, 0, 1, 1, 2, 3, 6)))
            s, e = _work(when, rng, earliest=end + FILING_DELAY)
            if e.date() != s.date() or e + FILING_DELAY >= cutoff:
                return  # stays open
            last = number == sessions
            add("FAILURE", group, code, s, e, step="RESTORE" if last else "SESSION")
            if number == 0 and rng.random() < 0.35:  # parts asked for while it is stopped
                asked = e + 2 * FILING_DELAY
                if not last and asked + FILING_DELAY < cutoff:
                    add("MATERIAL_REQUEST", group, code, asked, None)
                    e = asked + FILING_DELAY
            end, when = e, e.date()
        free_from[code] = end + FILING_DELAY

    for back in range(days, 0, -1):
        day = today - timedelta(days=back)
        for group, codes in equipment.items():
            rate = GROUPS[group][2]
            for _ in range(_count(rate * (0.6 if day.weekday() == 4 else 1), rng)):  # quieter on Fridays
                failure(group, rng.choices(codes, weights[group])[0], day)
            for _ in range(_count(rate * 1.4, rng)):
                start, end = _work(day, rng)
                if rng.random() < 0.15:
                    add("MONITORING", group, rng.choice(codes), start, None, date_only=True)
                elif end.date() == day:
                    add("MONITORING", group, rng.choice(codes), start, end)
            if rng.random() < rate * 0.2:
                add("MATERIAL_REQUEST", group, rng.choice((None, *codes[:5])), _work(day, rng)[0], None)
            if rng.random() < rate * 0.2:
                add("TOPIC", group, None, _work(day, rng)[0], None)
    return sorted(actions, key=lambda a: a.at)
