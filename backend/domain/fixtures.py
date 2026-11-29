from datetime import date, timedelta
from random import Random

BAYS = (
    ("BAY-N01", "北窗外排一号", "crosswind", 6500, False),
    ("BAY-N02", "北窗网托二号", "crosswind", 4200, True),
    ("BAY-S01", "南墙内排一号", "sheltered", 7000, True),
)


def observed_durations():
    rng = Random(161125)
    first_day = date(2026, 8, 1)
    for exposure, exposure_tag, extra in (("crosswind", "X", 0), ("sheltered", "S", 23)):
        for textile, textile_tag, base in (("cotton", "C", 58), ("denim", "D", 110), ("wool", "W", 93)):
            for i in range(72):
                weight = rng.randrange(750, 6501, 250)
                humidity = rng.randint(35, 90)
                duration = round(
                    base + extra + 8 * weight / 1000 + 1.7 * (humidity - 35) + rng.gauss(0, 12)
                )
                yield (
                    f"OBS-{exposure_tag}{textile_tag}-{i:03d}", exposure, textile,
                    weight, humidity, duration, first_day + timedelta(days=i),
                )
