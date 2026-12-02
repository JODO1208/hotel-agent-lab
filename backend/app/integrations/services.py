"""External services behind one interface each: a simulated and a live implementation (Version 5.4).

Learning notes
- **Provider pattern:** the tool only knows `WeatherService.forecast()`. Whether the numbers come from a
  deterministic simulation or from Open-Meteo is configuration – tests and evaluations stay reproducible.
- **No silent fallback to fake data:** if the live API fails, the tool reports "unavailable". Falling back to
  simulated weather would look real to the guest – an invented forecast is a hallucination by design.
- **Source labelling:** every result says where it comes from (`source`), so the answer and the AI Lab can
  show it.
"""

import hashlib
from datetime import date, timedelta
from typing import Literal

import httpx
from pydantic import BaseModel, Field, ValidationError

from app.integrations.http import CallStats, IntegrationError, SafeHttp, TTLCache

Mode = Literal["simulated", "live"]

# WMO weather codes (used by Open-Meteo) -> plain English; the LLM translates for the guest.
WMO = {
    0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "rain showers", 81: "rain showers",
    82: "violent rain showers", 85: "snow showers", 86: "heavy snow showers", 95: "thunderstorm",
    96: "thunderstorm with hail", 99: "thunderstorm with hail",
}

# Currencies a guest may ask for (allow-list – the model cannot send arbitrary strings to the API)
CURRENCIES = ("USD", "GBP", "CHF", "JPY", "CNY", "CAD", "AUD", "SEK", "NOK", "DKK", "PLN", "CZK")
# Simulated rates: plausible, fixed, clearly labelled – never presented as today's market rate
SIMULATED_RATES = {"USD": 1.09, "GBP": 0.84, "CHF": 0.93, "JPY": 162.0, "CNY": 7.8, "CAD": 1.5, "AUD": 1.65,
                   "SEK": 11.4, "NOK": 11.7, "DKK": 7.46, "PLN": 4.3, "CZK": 25.0}


class DayForecast(BaseModel):
    date: date
    condition: str
    weather_code: int
    temp_min_c: float
    temp_max_c: float
    precipitation_probability: int | None = None


class Forecast(BaseModel):
    source: str
    simulated: bool
    location: str
    days: list[DayForecast]


class Conversion(BaseModel):
    source: str
    simulated: bool
    amount_eur: float
    currency: str
    rate: float
    converted: float
    rate_date: date


# --- Live API response schemas (strict: anything unexpected is rejected) ---------------------------

class _OpenMeteoDaily(BaseModel):
    time: list[date]
    weather_code: list[int]
    temperature_2m_max: list[float]
    temperature_2m_min: list[float]
    precipitation_probability_max: list[int | None]


class _OpenMeteo(BaseModel):
    daily: _OpenMeteoDaily


class _FxRate(BaseModel):
    date: date
    base: Literal["EUR"]
    quote: str = Field(pattern=r"^[A-Z]{3}$")
    rate: float = Field(gt=0, lt=100_000)


class WeatherService:
    name = "weather"
    live_provider = "Open-Meteo"
    host = "api.open-meteo.com"

    def __init__(self, mode: Mode, http: SafeHttp, latitude: float, longitude: float, timezone: str,
                 location: str, ttl_seconds: float = 1800):
        self.mode: Mode = mode
        self.stats = CallStats()
        self._http, self._lat, self._lon, self._tz, self.location = http, latitude, longitude, timezone, location
        self._cache = TTLCache(ttl_seconds)

    def forecast(self, today: date, days: int = 7) -> Forecast:
        if self.mode == "simulated":
            return self._simulated(today, days)
        cached = self._cache.get((today, days))
        if cached is not None:
            self.stats.cache_hits += 1
            return cached
        data = self._http.get_json(f"https://{self.host}/v1/forecast", {
            "latitude": self._lat, "longitude": self._lon, "timezone": self._tz, "forecast_days": days,
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        }, self.stats)
        try:
            d = _OpenMeteo.model_validate(data).daily
        except ValidationError as exc:
            self.stats.errors += 1
            self.stats.last_error = "unexpected response format"
            raise IntegrationError("The weather service returned unexpected data") from exc
        result = Forecast(source=self.live_provider, simulated=False, location=self.location, days=[
            DayForecast(date=t, condition=WMO.get(c, "unknown"), weather_code=c, temp_min_c=lo, temp_max_c=hi,
                        precipitation_probability=p)
            for t, c, hi, lo, p in zip(d.time, d.weather_code, d.temperature_2m_max, d.temperature_2m_min,
                                       d.precipitation_probability_max)
        ])
        self._cache.put((today, days), result)
        return result

    def _simulated(self, today: date, days: int) -> Forecast:
        """Deterministic: the same date always gives the same weather (tests, evaluations, demos)."""
        self.stats.calls += 1
        out = []
        codes = [0, 1, 2, 3, 3, 61, 63, 80, 45, 2]
        for i in range(days):
            d = today + timedelta(days=i)
            h = int(hashlib.sha256(d.isoformat().encode()).hexdigest(), 16)
            base = [2, 3, 6, 10, 15, 18, 21, 20, 16, 11, 6, 3][d.month - 1]  # typical daily max, northern Germany
            code = codes[h % len(codes)]
            hi = base + (h >> 8) % 5 - 2
            out.append(DayForecast(date=d, condition=WMO[code], weather_code=code, temp_min_c=hi - 4 - (h >> 16) % 3,
                                   temp_max_c=hi, precipitation_probability=70 if code >= 51 else (h >> 24) % 30))
        return Forecast(source="simulated", simulated=True, location=self.location, days=out)


class CurrencyService:
    name = "currency"
    live_provider = "Frankfurter (ECB reference rates)"
    host = "api.frankfurter.dev"

    def __init__(self, mode: Mode, http: SafeHttp, ttl_seconds: float = 6 * 3600):
        self.mode: Mode = mode
        self.stats = CallStats()
        self._http = http
        self._cache = TTLCache(ttl_seconds)

    def convert(self, amount_eur: float, currency: str, today: date) -> Conversion:
        currency = currency.strip().upper()
        if currency not in CURRENCIES:
            raise ValueError(f"Unsupported currency. Supported: {', '.join(CURRENCIES)}")
        if self.mode == "simulated":
            self.stats.calls += 1
            rate, rate_date, source, simulated = SIMULATED_RATES[currency], today, "simulated", True
        else:
            rate, rate_date = self._live_rate(currency)
            source, simulated = self.live_provider, False
        return Conversion(source=source, simulated=simulated, amount_eur=round(amount_eur, 2), currency=currency,
                          rate=rate, converted=round(amount_eur * rate, 2), rate_date=rate_date)

    def _live_rate(self, currency: str) -> tuple[float, date]:
        cached = self._cache.get("rates")
        if cached is None:
            data = self._http.get_json(f"https://{self.host}/v2/rates",
                                       {"base": "EUR", "quotes": ",".join(CURRENCIES)}, self.stats)
            try:
                rows = [_FxRate.model_validate(r) for r in data]
            except (ValidationError, TypeError) as exc:
                self.stats.errors += 1
                self.stats.last_error = "unexpected response format"
                raise IntegrationError("The exchange-rate service returned unexpected data") from exc
            cached = {r.quote: (r.rate, r.date) for r in rows}
            self._cache.put("rates", cached)
        else:
            self.stats.cache_hits += 1
        if currency not in cached:
            raise IntegrationError(f"No rate for {currency}")
        return cached[currency]


class Integrations:
    """All external services of the app, built once at startup."""

    def __init__(self, weather: WeatherService, currency: CurrencyService):
        self.weather = weather
        self.currency = currency

    @property
    def all(self) -> dict[str, WeatherService | CurrencyService]:
        return {"weather": self.weather, "currency": self.currency}

    def status(self) -> list[dict]:
        return [{
            "name": name, "mode": svc.mode, "live_provider": svc.live_provider, "host": svc.host,
            **svc.stats.as_dict(),
        } for name, svc in self.all.items()]


def build_integrations(settings, transport: httpx.BaseTransport | None = None) -> Integrations:
    http = SafeHttp({WeatherService.host, CurrencyService.host}, settings.integration_timeout_seconds, transport)
    return Integrations(
        weather=WeatherService(settings.weather_mode, http, settings.hotel_latitude, settings.hotel_longitude,
                               settings.hotel_timezone, settings.hotel_location_label),
        currency=CurrencyService(settings.currency_mode, http),
    )
