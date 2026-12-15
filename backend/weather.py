"""Place geocoding (Korean + foreign languages) and coordinate-based weather lookup."""
from datetime import date
from math import isfinite
import re
from threading import Lock
from time import monotonic
import requests

WMO_WEATHER_CODES = {
    0: "맑음",
    1: "대체로 맑음",
    2: "구름 조금",
    3: "흐림",
    45: "안개",
    48: "서리 안개",
    51: "이슬비 (약함)",
    53: "이슬비 (보통)",
    55: "이슬비 (강함)",
    56: "어는 이슬비 (약함)",
    57: "어는 이슬비 (강함)",
    61: "비 (약함)",
    63: "비 (보통)",
    65: "비 (강함)",
    66: "어는 비 (약함)",
    67: "어는 비 (강함)",
    71: "눈 (약함)",
    73: "눈 (보통)",
    75: "눈 (강함)",
    77: "싸락눈",
    80: "소나기 (약함)",
    81: "소나기 (보통)",
    82: "소나기 (강함)",
    85: "눈보라 (약함)",
    86: "눈보라 (강함)",
    95: "뇌우",
    96: "우박 동반 뇌우 (약함)",
    99: "우박 동반 뇌우 (강함)",
}

_PLACE_CACHE_TTL = 300.0
_PLACE_CACHE_MAX = 512
_WEATHER_CACHE_TTL = 600.0
_WEATHER_CACHE_MAX = 1024

_LANG_CODE_RE = re.compile(r"[a-z]{2}\Z", re.ASCII)
_HANGUL_RE = re.compile(r"[\uac00-\ud7a3\u3131-\u318e]")
_KANA_RE = re.compile(r"[\u3040-\u30ff]")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_NON_KOREAN_ASCII_RE = re.compile(r"[A-Za-z0-9]")

_PHOTON_SUPPORTED_LANGS = {"en", "de", "fr"}
_HTTP_HEADERS = {"User-Agent": "N-Trip/1.1 (KWU Opensource Travel Planner)"}

_cache_lock = Lock()
_place_cache: dict[tuple[str, int, str], tuple[float, list[dict]]] = {}
_weather_cache: dict[tuple[float, float], tuple[float, dict]] = {}


class InvalidWeatherQuery(ValueError):
    pass


class WeatherUpstreamError(Exception):
    pass


def weather_icon(code: int | None) -> str:
    if code is None:
        return "🌡️"
    if code == 0:
        return "☀️"
    if code in (1, 2):
        return "🌤️"
    if code == 3:
        return "☁️"
    if code in (45, 48):
        return "🌫️"
    if code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82):
        return "🌧️"
    if code in (71, 73, 75, 77, 85, 86):
        return "❄️"
    if code in (95, 96, 99):
        return "⛈️"
    return "🌡️"


def clear_caches() -> None:
    with _cache_lock:
        _place_cache.clear()
        _weather_cache.clear()


def _prune_cache(cache: dict, ttl: float, max_size: int, now: float) -> None:
    expired = [key for key, (ts, _) in cache.items() if now - ts >= ttl]
    for key in expired:
        del cache[key]
    while len(cache) >= max_size:
        oldest_key = next(iter(cache))
        del cache[oldest_key]


def _safe_list_value(data: dict, key: str, index: int, default=None):
    values = data.get(key)
    if not isinstance(values, list):
        return default
    if 0 <= index < len(values):
        return values[index]
    return default


def _resolve_language(query: str, lang: str) -> tuple[str, str, str, str]:
    """Validate lang and return (normalized_lang, primary, accept_lang, wiki_lang)."""
    if not isinstance(lang, str):
        raise InvalidWeatherQuery("언어 코드는 auto 또는 2자리 영문 코드(예: ko, en, ja)여야 합니다.")
    cleaned_lang = lang.strip().lower()
    if cleaned_lang != "auto" and not _LANG_CODE_RE.fullmatch(cleaned_lang):
        raise InvalidWeatherQuery("언어 코드는 auto 또는 2자리 영문 코드(예: ko, en, ja)여야 합니다.")

    if cleaned_lang != "auto":
        primary = cleaned_lang
        ordered = []
        for code in (cleaned_lang, "en", "ko"):
            if code not in ordered:
                ordered.append(code)
        return cleaned_lang, primary, ",".join(ordered), cleaned_lang

    if _HANGUL_RE.search(query):
        return "auto", "ko", "ko,en", "ko"
    if _KANA_RE.search(query):
        return "auto", "ja", "ja,en,ko", "ja"
    if _CJK_RE.search(query):
        return "auto", "ja", "ja,zh,en,ko", "ja"
    return "auto", "en", "en,ko", "en"


def _dedupe_places(places: list[dict], limit: int) -> list[dict]:
    seen = set()
    unique = []
    for place in places:
        key = (
            round(place["latitude"], 3),
            round(place["longitude"], 3),
            place["name"].strip().lower(),
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(place)
        if len(unique) >= limit:
            break
    return unique


def _search_nominatim(query: str, limit: int, accept_lang: str = "ko,en") -> list[dict]:
    response = requests.get(
        "https://nominatim.openstreetmap.org/search",
        params={
            "q": query,
            "format": "jsonv2",
            "limit": limit,
            "accept-language": accept_lang,
        },
        headers=_HTTP_HEADERS,
        timeout=6,
    )
    response.raise_for_status()
    rows = response.json()
    if not isinstance(rows, list):
        raise ValueError("unexpected nominatim payload")

    places = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        try:
            lat = float(item["lat"])
            lon = float(item["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        if not (isfinite(lat) and isfinite(lon)):
            continue
        display_name = str(item.get("display_name") or "").strip()
        short_name = str(item.get("name") or "").strip()
        if not short_name and display_name:
            short_name = display_name.split(",", 1)[0].strip()
        if not short_name:
            continue
        places.append(
            {
                "name": short_name,
                "display_name": display_name or short_name,
                "latitude": round(lat, 6),
                "longitude": round(lon, 6),
                "category": str(item.get("type") or item.get("category") or "place"),
            }
        )
    return places


def _search_photon(query: str, limit: int, primary_lang: str = "en") -> list[dict]:
    params = {"q": query, "limit": limit}
    if primary_lang in _PHOTON_SUPPORTED_LANGS:
        params["lang"] = primary_lang

    response = requests.get(
        "https://photon.komoot.io/api/",
        params=params,
        headers=_HTTP_HEADERS,
        timeout=6,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("unexpected photon payload")
    features = payload.get("features") or []
    if not isinstance(features, list):
        return []

    places = []
    for feature in features:
        if not isinstance(feature, dict):
            continue
        geometry = feature.get("geometry") or {}
        coords = geometry.get("coordinates") if isinstance(geometry, dict) else None
        if not isinstance(coords, list) or len(coords) < 2:
            continue
        try:
            lon = float(coords[0])
            lat = float(coords[1])
        except (TypeError, ValueError):
            continue
        if not (isfinite(lat) and isfinite(lon)):
            continue

        props = feature.get("properties") if isinstance(feature.get("properties"), dict) else {}
        name = str(
            props.get("name")
            or props.get("city")
            or props.get("state")
            or props.get("country")
            or ""
        ).strip()
        if not name:
            continue

        parts = []
        for candidate in (
            name,
            props.get("street"),
            props.get("city"),
            props.get("state"),
            props.get("country"),
        ):
            text = str(candidate or "").strip()
            if text and text not in parts:
                parts.append(text)

        places.append(
            {
                "name": name,
                "display_name": ", ".join(parts) if parts else name,
                "latitude": round(lat, 6),
                "longitude": round(lon, 6),
                "category": str(props.get("osm_value") or props.get("type") or "place"),
            }
        )
    return places


def _search_open_meteo(query: str, limit: int, primary_lang: str = "ko") -> list[dict]:
    response = requests.get(
        "https://geocoding-api.open-meteo.com/v1/search",
        params={
            "name": query,
            "count": limit,
            "language": primary_lang,
            "format": "json",
        },
        timeout=6,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("unexpected geocoding payload")
    rows = payload.get("results") or []
    if not isinstance(rows, list):
        return []

    places = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        try:
            lat = float(item["latitude"])
            lon = float(item["longitude"])
        except (KeyError, TypeError, ValueError):
            continue
        if not (isfinite(lat) and isfinite(lon)):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        parts = [
            str(part).strip()
            for part in (name, item.get("admin1"), item.get("country"))
            if part and str(part).strip()
        ]
        deduped = []
        for part in parts:
            if part not in deduped:
                deduped.append(part)
        places.append(
            {
                "name": name,
                "display_name": ", ".join(deduped) if deduped else name,
                "latitude": round(lat, 6),
                "longitude": round(lon, 6),
                "category": "place",
            }
        )
    return places


def _search_wikipedia_places(query: str, limit: int, wiki_lang: str = "ko") -> list[dict]:
    response = requests.get(
        f"https://{wiki_lang}.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "generator": "search",
            "gsrsearch": query,
            "gsrlimit": min(limit, 5),
            "prop": "coordinates|langlinks|description",
            "lllang": "en",
            "format": "json",
        },
        headers=_HTTP_HEADERS,
        timeout=6,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("unexpected wikipedia payload")

    pages_dict = payload.get("query", {}).get("pages") if isinstance(payload.get("query"), dict) else None
    if not isinstance(pages_dict, dict) or not pages_dict:
        return []

    pages = sorted(pages_dict.values(), key=lambda p: p.get("index", 999))
    places = []
    bridge_titles = []

    for page in pages:
        if not isinstance(page, dict):
            continue
        title = str(page.get("title") or "").strip()
        if not title:
            continue

        langlinks = page.get("langlinks")
        en_title = None
        if isinstance(langlinks, list) and langlinks and isinstance(langlinks[0], dict):
            en_title = str(langlinks[0].get("*") or "").strip() or None

        coords_list = page.get("coordinates")
        if isinstance(coords_list, list) and coords_list and isinstance(coords_list[0], dict):
            try:
                lat = float(coords_list[0]["lat"])
                lon = float(coords_list[0]["lon"])
            except (KeyError, TypeError, ValueError):
                lat = lon = None
            if lat is not None and lon is not None and isfinite(lat) and isfinite(lon):
                desc = str(page.get("description") or "").strip()
                parts = [title]
                if en_title and en_title.lower() != title.lower():
                    parts.append(en_title)
                if desc:
                    parts.append(desc)
                places.append(
                    {
                        "name": title,
                        "display_name": " · ".join(parts),
                        "latitude": round(lat, 6),
                        "longitude": round(lon, 6),
                        "category": "landmark",
                    }
                )
                continue

        if en_title:
            bridge_titles.append((en_title, title))
        elif _NON_KOREAN_ASCII_RE.search(title) and not _HANGUL_RE.search(title):
            bridge_titles.append((title, title))

    if places:
        return places[:limit]

    for bridge_query, original_title in bridge_titles[:2]:
        bridged = []
        try:
            bridged = _search_photon(bridge_query, limit=2, primary_lang="en")
        except (requests.RequestException, ValueError):
            pass
        if not bridged:
            try:
                bridged = _search_nominatim(bridge_query, limit=2, accept_lang="en,ko")
            except (requests.RequestException, ValueError):
                pass
        for item in bridged:
            places.append(
                {
                    **item,
                    "name": original_title if original_title else item["name"],
                }
            )
            if len(places) >= limit:
                return places

    return places


def search_places(query: str, limit: int = 6, lang: str = "auto") -> list[dict]:
    """Search global places across Nominatim, Photon, Open-Meteo, and Wikipedia."""
    if not isinstance(query, str):
        raise InvalidWeatherQuery("검색어를 입력해 주세요.")
    cleaned = query.strip()
    if not 1 <= len(cleaned) <= 100:
        raise InvalidWeatherQuery("검색어는 1자 이상 100자 이하로 입력해 주세요.")
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 10:
        raise InvalidWeatherQuery("검색 결과 수는 1~10 사이여야 합니다.")

    normalized_lang, primary_lang, accept_lang, wiki_lang = _resolve_language(cleaned, lang)

    cache_key = (cleaned.lower(), limit, normalized_lang)
    now = monotonic()
    with _cache_lock:
        cached = _place_cache.get(cache_key)
        if cached and now - cached[0] < _PLACE_CACHE_TTL:
            return [dict(item) for item in cached[1]]

    provider_success = False
    results: list[dict] = []

    # 1. Nominatim (multilingual OSM)
    try:
        results.extend(_search_nominatim(cleaned, limit, accept_lang=accept_lang))
        provider_success = True
    except (requests.RequestException, ValueError):
        pass

    # 2. Photon (fuzzy OSM search — strong for foreign POIs and English/local names)
    if len(results) < limit:
        try:
            results.extend(_search_photon(cleaned, limit, primary_lang=primary_lang))
            provider_success = True
        except (requests.RequestException, ValueError):
            pass

    # 3. Open-Meteo Geocoding fallback (cities/regions)
    if not results:
        try:
            om_results = _search_open_meteo(cleaned, limit, primary_lang=primary_lang)
            provider_success = True
            if not om_results and primary_lang != "en":
                om_results = _search_open_meteo(cleaned, limit, primary_lang="en")
            results.extend(om_results)
        except (requests.RequestException, ValueError):
            pass

    # 4. Wikipedia landmark/bridge fallback (handles Korean exonyms like "도쿄 디즈니랜드", "시부야 스카이")
    if not results:
        try:
            results.extend(_search_wikipedia_places(cleaned, limit, wiki_lang=wiki_lang))
            provider_success = True
        except (requests.RequestException, ValueError):
            pass

    places = _dedupe_places(results, limit)
    if not places and not provider_success:
        raise WeatherUpstreamError("장소 검색 서비스에 연결할 수 없습니다.")

    with _cache_lock:
        _prune_cache(_place_cache, _PLACE_CACHE_TTL, _PLACE_CACHE_MAX, monotonic())
        _place_cache[cache_key] = (monotonic(), [dict(item) for item in places])

    return places


def _parse_target_date(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise InvalidWeatherQuery("날짜는 YYYY-MM-DD 형식이어야 합니다.")
    cleaned = value.strip()
    if not cleaned:
        return None
    try:
        parsed = date.fromisoformat(cleaned)
    except ValueError as exc:
        raise InvalidWeatherQuery("날짜는 YYYY-MM-DD 형식이어야 합니다.") from exc
    if parsed.isoformat() != cleaned:
        raise InvalidWeatherQuery("날짜는 YYYY-MM-DD 형식이어야 합니다.")
    return cleaned


def _fetch_forecast(lat: float, lon: float) -> dict:
    try:
        response = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": round(lat, 6),
                "longitude": round(lon, 6),
                "timezone": "auto",
                "forecast_days": 16,
                "current": (
                    "temperature_2m,apparent_temperature,relative_humidity_2m,"
                    "precipitation,weather_code,wind_speed_10m,is_day"
                ),
                "hourly": (
                    "temperature_2m,apparent_temperature,relative_humidity_2m,"
                    "precipitation_probability,precipitation,weather_code,wind_speed_10m"
                ),
                "daily": (
                    "weather_code,temperature_2m_max,temperature_2m_min,"
                    "precipitation_probability_max,precipitation_sum"
                ),
            },
            timeout=6,
        )
        response.raise_for_status()
        raw = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise WeatherUpstreamError(
            "날씨 정보를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요."
        ) from exc

    if not isinstance(raw, dict) or not isinstance(raw.get("current"), dict):
        raise WeatherUpstreamError(
            "날씨 정보를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요."
        )

    cur = raw["current"]
    cur_code = cur.get("weather_code")
    current = {
        "time": cur.get("time"),
        "temperature": cur.get("temperature_2m"),
        "apparent_temperature": cur.get("apparent_temperature"),
        "relative_humidity": cur.get("relative_humidity_2m"),
        "precipitation": cur.get("precipitation"),
        "wind_speed": cur.get("wind_speed_10m"),
        "is_day": bool(cur.get("is_day", 1)),
        "weather_code": cur_code,
        "weather_desc": WMO_WEATHER_CODES.get(cur_code, "정보 없음"),
        "weather_icon": weather_icon(cur_code),
    }

    daily_raw = raw.get("daily") if isinstance(raw.get("daily"), dict) else {}
    daily_times = daily_raw.get("time") if isinstance(daily_raw.get("time"), list) else []
    daily = []
    for idx, day_str in enumerate(daily_times):
        d_code = _safe_list_value(daily_raw, "weather_code", idx)
        daily.append(
            {
                "date": day_str,
                "weather_code": d_code,
                "weather_desc": WMO_WEATHER_CODES.get(d_code, "정보 없음"),
                "weather_icon": weather_icon(d_code),
                "temp_max": _safe_list_value(daily_raw, "temperature_2m_max", idx),
                "temp_min": _safe_list_value(daily_raw, "temperature_2m_min", idx),
                "precipitation_probability_max": _safe_list_value(
                    daily_raw, "precipitation_probability_max", idx
                ),
                "precipitation_sum": _safe_list_value(daily_raw, "precipitation_sum", idx),
            }
        )

    hourly_raw = raw.get("hourly") if isinstance(raw.get("hourly"), dict) else {}
    hourly_times = hourly_raw.get("time") if isinstance(hourly_raw.get("time"), list) else []
    hourly_by_date: dict[str, list[dict]] = {}
    for idx, time_val in enumerate(hourly_times):
        time_str = str(time_val or "")
        if len(time_str) < 10:
            continue
        day_key = time_str[:10]
        h_code = _safe_list_value(hourly_raw, "weather_code", idx)
        hourly_by_date.setdefault(day_key, []).append(
            {
                "time": time_str[11:16] if len(time_str) >= 16 else time_str,
                "datetime": time_str,
                "temperature": _safe_list_value(hourly_raw, "temperature_2m", idx),
                "apparent_temperature": _safe_list_value(hourly_raw, "apparent_temperature", idx),
                "relative_humidity": _safe_list_value(hourly_raw, "relative_humidity_2m", idx),
                "precipitation_probability": _safe_list_value(
                    hourly_raw, "precipitation_probability", idx
                ),
                "precipitation": _safe_list_value(hourly_raw, "precipitation", idx),
                "wind_speed": _safe_list_value(hourly_raw, "wind_speed_10m", idx),
                "weather_code": h_code,
                "weather_desc": WMO_WEATHER_CODES.get(h_code, "정보 없음"),
                "weather_icon": weather_icon(h_code),
            }
        )

    return {
        "timezone": raw.get("timezone"),
        "current": current,
        "daily": daily,
        "hourly_by_date": hourly_by_date,
    }


def get_weather_by_coords(
    latitude: float, longitude: float, target_date: str | None = None
) -> dict:
    """Return current, hourly (for target_date or today), and 7-day forecast for coordinates."""
    if isinstance(latitude, bool) or isinstance(longitude, bool):
        raise InvalidWeatherQuery("위도와 경도는 숫자여야 합니다.")
    try:
        lat = float(latitude)
        lon = float(longitude)
    except (TypeError, ValueError) as exc:
        raise InvalidWeatherQuery("위도와 경도는 숫자여야 합니다.") from exc

    if not (isfinite(lat) and isfinite(lon)) or not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
        raise InvalidWeatherQuery("위도는 -90~90, 경도는 -180~180 범위여야 합니다.")

    clean_date = _parse_target_date(target_date)
    cache_key = (round(lat, 2), round(lon, 2))
    now = monotonic()
    base_data = None
    with _cache_lock:
        cached = _weather_cache.get(cache_key)
        if cached and now - cached[0] < _WEATHER_CACHE_TTL:
            base_data = cached[1]

    if base_data is None:
        base_data = _fetch_forecast(lat, lon)
        with _cache_lock:
            _prune_cache(_weather_cache, _WEATHER_CACHE_TTL, _WEATHER_CACHE_MAX, monotonic())
            _weather_cache[cache_key] = (monotonic(), base_data)

    daily = base_data["daily"]
    scheduled_day = None
    if clean_date is not None:
        for entry in daily:
            if entry.get("date") == clean_date:
                scheduled_day = dict(entry)
                break

    hourly_by_date = base_data.get("hourly_by_date") or {}
    if clean_date is not None and clean_date in hourly_by_date:
        hourly_date = clean_date
        hourly_is_fallback = False
    else:
        current_day = str(base_data["current"].get("time") or "")[:10]
        if current_day in hourly_by_date:
            hourly_date = current_day
        else:
            hourly_date = next(iter(hourly_by_date), None)
        hourly_is_fallback = bool(clean_date and hourly_date and clean_date != hourly_date)

    hourly = [dict(item) for item in hourly_by_date.get(hourly_date, [])] if hourly_date else []

    return {
        "latitude": round(lat, 6),
        "longitude": round(lon, 6),
        "timezone": base_data["timezone"],
        "current": dict(base_data["current"]),
        "target_date": clean_date,
        "scheduled_day": scheduled_day,
        "hourly_date": hourly_date,
        "hourly_is_fallback": hourly_is_fallback,
        "hourly": hourly,
        "daily": [dict(item) for item in daily[:7]],
    }
