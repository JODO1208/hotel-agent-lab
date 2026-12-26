"""Occupancy forecast and price proposals (Version 12).

Learning note – a forecast without a language model
Numbers are not a job for an LLM. Two small, explainable steps do it better:

1. **Demand model:** a linear regression on the logarithm of the requests of the last two years. Month, weekday and the calendar (holidays, town events) each
   get a factor – "Saturday: 16 % more". The logarithm turns the factors into sums, and sums are what a linear model can learn.
2. **Pick-up:** what is already booked is certain; only the rest is guessed. The past shows which share usually comes in the last 14 days
   (`usual share`). Forecast = booked + demand × the share that is still to come. The closer the night, the less is guessed.

How good is it? `quality` hides the last nine weeks from the model, lets it predict them and compares with what really happened – and with the
simplest forecast there is ("like the same weekday last week"). A model that does not beat that is not worth having.
   (One year of history was not enough for this test: hide October and November from it, and the model has never seen an autumn. In summer it was
   then worse than "like last week" – with two years, every season in the test has been seen once before.)

**Prices:** for every night the price is searched at which the expected revenue is highest. If more people want to come than rooms are left, the
price may rise until the rooms just fill. That guests react to prices is an assumption (`REACTION`), not a measurement – the page says so.
"""

import math
import sqlite3
from datetime import date, timedelta
from functools import lru_cache

import numpy as np

from app.hotel import clock, demand, prices
from app.hotel.holidays import holiday_name

REACTION = 1.0  # assumed: 10 % dearer → 10 % fewer guests
STEPS = [.8, .9, 1.0, 1.1, 1.2, 1.3, 1.4]
MARKS = tuple(demand.EVENT_NAMES)
TEST_NIGHTS = 63
MIN_GAIN = 15  # euros per night – below that a new price is not worth the change


def _features(night: date) -> list[float]:
    mark = demand.calendar_mark(night)
    return [1.0, *(float(night.month == m) for m in range(2, 13)), *(float(night.weekday() == d) for d in range(1, 7)), *(float(mark == m) for m in MARKS)]


class Model:
    def __init__(self, rows: list[dict]):
        x = np.array([_features(r["night"]) for r in rows])
        y = np.log(np.maximum([r["requests"] for r in rows], 1))
        ridge = np.eye(x.shape[1]) * .3  # a little pull towards zero: some events happen on two nights a year
        ridge[0, 0] = 0
        self.weights = np.linalg.solve(x.T @ x + ridge, x.T @ y)
        self.share = {d: float(np.mean([r["by_lead"][d] / max(r["sold"], 1) for r in rows])) for d in demand.LEADS} | {0: 1.0}

    def requests(self, night: date) -> float:
        return float(np.exp(np.array(_features(night)) @ self.weights))

    def usual_share(self, lead: int) -> float:
        """Interpolated between the lead times the history knows."""
        points = sorted(self.share)
        return float(np.interp(lead, [*points, 120], [*(self.share[p] for p in points), 0.0]))

    def expect(self, night: date, lead: int, booked: int) -> float:
        """Rooms wanted in the end, more than there are rooms if the night is popular."""
        return booked + self.requests(night) * (1 - self.usual_share(lead))


def _error(rows: list[dict], predict) -> float:
    return round(float(np.mean([abs(predict(r) - r["sold"]) for r in rows])), 1)


@lru_cache(maxsize=4)
def _trained(today: date, capacity: int) -> tuple[Model, dict, dict[int, float]]:
    rows = demand.history(today, capacity)
    past, test = rows[:-TEST_NIGHTS], rows[-TEST_NIGHTS:]
    model, sold = Model(past), {r["night"]: r["sold"] for r in rows}

    def ours(lead: int):
        return lambda r: min(capacity, model.expect(r["night"], lead, r["by_lead"][lead]))

    quality = {"nights": len(test), "leads": [
        {"lead": lead, "error": _error(test, ours(lead)), "last_week": _error(test, lambda r, back=7 * math.ceil(lead / 7): sold[r["night"] - timedelta(days=back)])}
        for lead in (7, 14, 30)]}
    spread = {lead: float(np.std([ours(lead)(r) - r["sold"] for r in test])) for lead in demand.LEADS} | {0: 0.0}
    return Model(rows), quality, spread


def outlook(conn: sqlite3.Connection, days: int = 60) -> dict:
    today = clock.now(conn).date()
    capacity = demand.rooms_in_service(conn)
    model, quality, spread = _trained(today, capacity)
    booked, factors, no = demand.on_books(conn, today, days), prices.factors(conn, today, days), prices.declined(conn, today)
    listed = conn.execute("SELECT AVG(rt.base_price) FROM rooms r JOIN room_types rt ON rt.code = r.room_type_code WHERE r.status = 'in_service'").fetchone()[0]
    out = []
    for night, rooms in booked.items():
        lead = (night - today).days
        still = model.requests(night) * (1 - model.usual_share(lead)) if lead else 0.0
        reaction = REACTION + max(0.0, .65 - (rooms + still) / capacity)  # quiet nights: more travellers who compare prices
        now, free = factors[night], capacity - rooms
        expected = min(capacity, rooms + still * math.exp(-reaction * (now - 1)))
        sigma = float(np.interp(lead, sorted(spread), [spread[k] for k in sorted(spread)]))
        margin = 1.28 * sigma

        def revenue(factor: float, still=still, reaction=reaction, free=free, sigma=sigma) -> float:
            """Expected value over a quiet, a normal and a strong night: the forecast can be wrong, and a full house has no second chance."""
            cases = ((.3, max(0.0, still - 1.2 * sigma)), (.4, still), (.3, still + 1.2 * sigma))
            return listed * factor * sum(p * min(free, more * math.exp(-reaction * (factor - 1))) for p, more in cases)

        best = max(STEPS, key=revenue)
        gain = revenue(best) - revenue(now)
        propose = lead > 0 and free > 0 and abs(best - now) >= .095 and gain >= MIN_GAIN and no.get(night) != best
        mark = demand.calendar_mark(night)
        out.append({"day": night, "booked": rooms, "expected": round(expected, 1), "low": round(max(rooms, expected - margin), 1), "high": round(min(capacity, expected + margin), 1),
                    "requests": round(rooms + still, 1), "factor": now, "mark": demand.EVENT_NAMES.get(mark) if mark and mark != "bridge" else holiday_name(night) or (demand.EVENT_NAMES["bridge"] if mark else None),
                    "proposal": best if propose else None, "gain": round(gain) if propose else 0})
    return {"today": today, "capacity": capacity, "list_price": round(listed, 2), "days": out, "proposals": _ranges(out, capacity), "quality": quality,
            "factors": _explain(model), "reaction_percent": round(REACTION * 10)}


def _ranges(days: list[dict], capacity: int) -> list[dict]:
    """Neighbouring nights with the same proposal become one – nobody wants to click sixty times."""
    out: list[dict] = []
    for d in days:
        if d["proposal"] is None:
            continue
        last = out[-1] if out else None
        if last and last["factor"] == d["proposal"] and last["current"] == d["factor"] and d["day"] - last["to"] == timedelta(days=1):
            last["to"] = d["day"]
            last["gain"] += d["gain"]
            last["_days"].append(d)
        else:
            out.append({"from": d["day"], "to": d["day"], "factor": d["proposal"], "current": d["factor"], "gain": d["gain"], "_days": [d]})
    for p in out:
        nights = p.pop("_days")
        wanted, booked = (sum(n[k] for n in nights) / len(nights) for k in ("requests", "booked"))
        marks = list(dict.fromkeys(n["mark"] for n in nights if n["mark"]))
        p |= {"requests": round(wanted), "booked": round(booked), "marks": marks,
              "reason": "more_than_rooms" if wanted > capacity else "strong" if p["factor"] > p["current"] else "quiet"}
    return out


def _explain(model: Model) -> dict:
    """What the model has learned, as percentages against an average month and weekday."""
    names = {"month": range(1, 12), "weekday": range(12, 18)}
    out = {}
    for name, index in names.items():
        values = [0.0, *(float(model.weights[i]) for i in index)]
        middle = sum(values) / len(values)
        out[name] = [round((math.exp(v - middle) - 1) * 100) for v in values]
    out["marks"] = [{"name": demand.EVENT_NAMES[m], "percent": round((math.exp(float(model.weights[18 + i])) - 1) * 100)} for i, m in enumerate(MARKS)]
    return out
