"""FastAPI routes for place geocoding search and coordinate weather forecasts."""
from fastapi import APIRouter, HTTPException, Query

import weather
from weather import InvalidWeatherQuery, WeatherUpstreamError

router = APIRouter(tags=["places-weather"])


@router.get("/api/places/search")
def search_places_route(
    q: str = Query(min_length=1, max_length=100),
    limit: int = Query(default=6, ge=1, le=10),
    lang: str = Query(default="auto", min_length=2, max_length=10),
):
    try:
        places = weather.search_places(q, limit=limit, lang=lang)
    except InvalidWeatherQuery as exc:
        raise HTTPException(400, str(exc)) from None
    except WeatherUpstreamError as exc:
        raise HTTPException(503, str(exc)) from None
    return {"query": q.strip(), "lang": lang.strip().lower(), "places": places}


@router.get("/api/weather")
def get_weather_route(
    lat: float = Query(ge=-90, le=90),
    lon: float = Query(ge=-180, le=180),
    date: str | None = Query(default=None),
):
    try:
        data = weather.get_weather_by_coords(lat, lon, target_date=date)
    except InvalidWeatherQuery as exc:
        raise HTTPException(400, str(exc)) from None
    except WeatherUpstreamError as exc:
        raise HTTPException(503, str(exc)) from None
    return {"weather": data}
