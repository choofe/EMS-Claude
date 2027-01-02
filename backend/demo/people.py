"""People of the demo data: from a local `directory.json` (real names, never committed) or made up.

Mobile numbers are always random; a personnel code is used only when the file has a valid, unused one."""
import json
import random
from dataclasses import dataclass, field
from pathlib import Path

from app.core.errors import DomainError
from app.core.normalize import canonical_personnel_code

MOBILE_PREFIXES = ("0912", "0910", "0919", "0935", "0921")
# group id in directory.json -> demo group code
GROUP_IDS = {"escalators": "ESC", "elevators": "ELV", "doors": "DOOR", "spider-lifts": "BMU",
             "central-workshop": "PA", "vehicle-workshop": "VEH",
             "fcm": "FCM"}
ROLE_IDS = ("management", "experts", "administration")
FIRST = ("علی", "رضا", "حسین", "مهدی", "محمد", "سعید", "امیر", "حمید", "مجید", "وحید", "بهروز", "فرهاد", "نیما")
LAST = ("احمدی", "محمدی", "رضایی", "کریمی", "موسوی", "جعفری", "صادقی", "رحیمی", "کاظمی", "اکبری", "نوری", "عباسی")


@dataclass
class Person:
    name: str
    groups: list[str] = field(default_factory=list)  # demo group codes
    role_ids: set[str] = field(default_factory=set)  # of ROLE_IDS
    active: bool = True
    code: int | None = None
    mobile: str = ""


def _complete(people: list[Person], rng: random.Random) -> list[Person]:
    taken = {p.code for p in people if p.code}
    free = iter(rng.sample([n for n in range(100, 10000) if n not in taken], len(people)))
    mobiles: set[str] = set()
    for person in people:
        person.code = person.code or next(free)
        while not person.mobile or person.mobile in mobiles:
            person.mobile = rng.choice(MOBILE_PREFIXES) + f"{rng.randrange(10**7):07d}"
        mobiles.add(person.mobile)
    return people


def load_people(path: Path, rng: random.Random) -> list[Person]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    people: dict[str, Person] = {}
    codes: set[int] = set()
    for row in data["people"]:
        try:
            code = canonical_personnel_code(row.get("Personnel_ID", ""))
        except DomainError:
            code = None
        code = None if code in codes else code
        codes.add(code)
        # Arabic yeh/kaf -> Persian, so the search finds what people type
        name = " ".join(row["name"].replace("\u064a", "\u06cc").replace("\u0643", "\u06a9").split())
        people[row["id"]] = Person(name=name, active=row.get("isActive", True), code=code)
    for row in data["memberships"]:
        person = people.get(row["personId"])
        if person is None:
            continue
        if row["groupId"] in ROLE_IDS:
            person.role_ids.add(row["groupId"])
        elif row["groupId"] in GROUP_IDS:
            person.groups.append(GROUP_IDS[row["groupId"]])
    return _complete(list(people.values()), rng)


def synthetic_people(rng: random.Random) -> list[Person]:
    sizes = {"ESC": 12, "ELV": 10, "DOOR": 4, "BMU": 3, "PA": 4, "VEH": 5}
    names = rng.sample([f"{f} {l}" for f in FIRST for l in LAST], sum(sizes.values()) + 7)
    people = [Person(names.pop(), [code]) for code, n in sizes.items() for _ in range(n)]
    people += [Person(names.pop(), role_ids={"experts"}) for _ in range(5)]
    people += [Person(names.pop(), role_ids={"management"}), Person(names.pop(), role_ids={"administration"})]
    return _complete(people, rng)
