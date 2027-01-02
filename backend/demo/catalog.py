"""Fixed content of the demo data: groups, equipment codes, lists and report texts. All invented."""
import random

# code -> (name, equipment count, failures per day)
GROUPS = {
    "ESC": ("پله برقی", 48, 1.3),
    "ELV": ("آسانسور", 36, 1.1),
    "DOOR": ("درب‌ها", 40, 0.7),
    "BMU": ("اسپایدر لیفت", 8, 0.15),
    "FCM": ("تعمیرگاه نظافتی", 20, 0.4),
    "PA": ("مرکز تعمیرات", 24, 0.4),
    "VEH": ("تعمیرات خودرو", 12, 0.25),
}
BORROWED_STAFF = {"FCM": "VEH"}  # the directory has no FCM members

FAILURE_TYPES = {
    "ESC": ("پارگی هندریل", "شکستگی شانهٔ پله", "عملکرد سنسور ایمنی", "صدای غیرعادی گیربکس"),
    "ELV": ("گیر کردن درب کابین", "خطای تابلو فرمان", "تراز نبودن طبقه", "خرابی شستی احضار"),
    "DOOR": ("خرابی موتور درب", "قطع سنسور حرکتی", "خارج شدن لنگه از ریل", "خطای برد کنترل"),
    "BMU": ("خطای لیمیت سوئیچ", "نشتی هیدرولیک", "ساییدگی سیم بکسل"),
    "FCM": ("سوختن موتور مکش", "خرابی باتری", "گرفتگی مسیر آب"),
    "PA": ("شکستگی قطعهٔ فلزی", "نشتی لوله", "اتصالی برق"),
    "VEH": ("خرابی باتری خودرو", "پنچری", "خطای موتور"),
}
RESTORE_ACTIONS = ("ریست و راه‌اندازی", "روانکاری", "رفع اتصالی", "جوشکاری و تعمیر", "تمیزکاری سنسور")
GENERAL_PARTS = (("گریس", "کیلوگرم"), ("پیچ و مهره", "عدد"), ("کابل برق", "متر"), ("بست کمربندی", "بسته"))
GROUP_PARTS = {
    "ESC": (("هندریل", "متر"), ("شانهٔ پله", "عدد"), ("غلتک پله", "عدد"), ("سنسور ایمنی", "عدد")),
    "ELV": (("کفشک درب", "عدد"), ("شستی احضار", "عدد"), ("رله", "عدد"), ("روغن ریل", "لیتر")),
    "DOOR": (("تسمه", "متر"), ("موتور درب", "عدد"), ("سنسور حرکتی", "عدد"), ("قرقره", "عدد")),
    "BMU": (("روغن هیدرولیک", "لیتر"), ("لیمیت سوئیچ", "عدد"), ("سیم بکسل", "متر")),
    "FCM": (("زغال موتور", "عدد"), ("باتری ۱۲ ولت", "عدد"), ("برس", "عدد")),
    "PA": (("الکترود", "بسته"), ("ورق فلزی", "عدد"), ("شیر یک‌طرفه", "عدد")),
    "VEH": (("روغن موتور", "لیتر"), ("فیلتر", "عدد"), ("لاستیک", "عدد")),
}
FAILURE_TEXT = ("توقف دستگاه گزارش شد و بررسی انجام شد.", "ایراد مشاهده و قطعات مربوطه بازدید شد.",
                "دستگاه با خطا متوقف بود؛ عیب‌یابی انجام شد.", "پس از اعلام بهره‌بردار به محل مراجعه شد.")
SESSION_TEXT = ("ادامهٔ عیب‌یابی و باز کردن قطعات.", "بخشی از کار انجام شد؛ ادامه در نوبت بعد.")
RESTORE_TEXT = ("ایراد رفع و دستگاه تست و راه‌اندازی شد.", "قطعه تعویض و دستگاه تحویل بهره‌بردار شد.")
MONITORING_TEXT = ("بازدید دوره‌ای و کنترل عملکرد.", "تست سلامت دستگاه؛ مورد خاصی نبود.", "پایش صدا و دمای موتور.")
TOPIC_TEXT = ("پیگیری نقشه و مدارک فنی.", "هماهنگی دسترسی به محل کار.", "مرتب‌سازی انبار ابزار.")
REQUEST_TEXT = ("اقلام زیر برای ادامهٔ کار لازم است.", "درخواست تأمین برای موجودی گروه.")


def _escalator_like(prefix: str, suffixes: int, rng: random.Random) -> str:
    wing = rng.choice("GPE")
    number = rng.randrange(4) if wing == "G" else rng.choice((1, 2))
    if wing == "E":
        place = rng.choice((18, 19))
    elif wing == "P" and number == 2:
        place = rng.choice((13, 16))
    else:
        place = rng.choice((2, 4, 6, 8, 10, 12, 13, 15, 16))
    return f"{prefix}-{wing}{number}-{place:02d}.{rng.randint(1, suffixes)}"


def _elevator(rng: random.Random) -> str:
    passenger = (2, 3, 6, 7, 10, 11)
    if rng.random() < 0.6:
        prefix, shaft = "PE", rng.choice(passenger)
    else:
        prefix, shaft = "SE", rng.choice([n for n in range(2, 19) if n not in passenger])
    return f"{prefix}-{shaft:02d}-{rng.randint(1, 3)}.{rng.randint(1, 2)}"


def equipment_codes(group: str, count: int, rng: random.Random) -> list[str]:
    make = {"ESC": lambda: _escalator_like("ES", 2, rng), "DOOR": lambda: _escalator_like("SL", 6, rng),
            "ELV": lambda: _elevator(rng)}.get(group)
    if make is None:
        return [f"{group}-{n:02d}" for n in range(1, count + 1)]
    codes: set[str] = set()
    while len(codes) < count:
        codes.add(make())
    return sorted(codes)
