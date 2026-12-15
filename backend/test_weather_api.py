"""Unit tests for place search (/api/places/search) and coordinate weather (/api/weather)."""
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
import requests

import main
import weather


def _mock_json_response(payload):
    resp = Mock()
    resp.raise_for_status.return_value = None
    resp.json.return_value = payload
    return resp


class WeatherApiTests(unittest.TestCase):
    def setUp(self):
        weather.clear_caches()
        self.client = TestClient(main.app)

    def test_search_places_nominatim_success_and_cached(self):
        calls = []

        def fake_get(url, **kwargs):
            calls.append((url, kwargs.get("params", {})))
            if "nominatim" in url:
                return _mock_json_response(
                    [
                        {
                            "name": "성산일출봉",
                            "display_name": "성산일출봉, 서귀포시, 제주특별자치도, 대한민국",
                            "lat": "33.458056",
                            "lon": "126.942500",
                            "type": "peak",
                        }
                    ]
                )
            if "photon.komoot.io" in url:
                return _mock_json_response({"features": []})
            raise AssertionError(f"unexpected url: {url}")

        with patch.object(weather.requests, "get", side_effect=fake_get):
            res1 = self.client.get("/api/places/search?q=%EC%84%B1%EC%82%B0%EC%9D%BC%EC%B6%9C%EB%B4%89&limit=5")
            self.assertEqual(res1.status_code, 200, res1.text)
            places = res1.json()["places"]
            self.assertEqual(len(places), 1)
            self.assertEqual(places[0]["name"], "성산일출봉")
            self.assertEqual(places[0]["latitude"], 33.458056)
            self.assertEqual(places[0]["longitude"], 126.9425)

            initial_call_count = len(calls)
            # Second identical query hits cache without another HTTP call.
            res2 = self.client.get("/api/places/search?q=%EC%84%B1%EC%82%B0%EC%9D%BC%EC%B6%9C%EB%B4%89&limit=5")
            self.assertEqual(res2.status_code, 200)
            self.assertEqual(len(calls), initial_call_count)

    def test_search_places_language_routing_and_cache_isolation(self):
        calls = []

        def fake_get(url, **kwargs):
            params = kwargs.get("params", {})
            calls.append((url, params))
            if "nominatim" in url:
                return _mock_json_response(
                    [
                        {
                            "name": "Tokyo Tower",
                            "display_name": "Tokyo Tower, Minato, Tokyo, Japan",
                            "lat": "35.658580",
                            "lon": "139.745433",
                            "type": "tower",
                        }
                    ]
                )
            if "photon.komoot.io" in url:
                return _mock_json_response({"features": []})
            raise AssertionError(f"unexpected url: {url}")

        with patch.object(weather.requests, "get", side_effect=fake_get):
            res_en = self.client.get("/api/places/search?q=Tokyo%20Tower&lang=en")
            self.assertEqual(res_en.status_code, 200, res_en.text)
            self.assertEqual(res_en.json()["lang"], "en")
            self.assertEqual(calls[0][1]["accept-language"], "en,ko")
            self.assertEqual(calls[1][1].get("lang"), "en")

            calls.clear()
            # Different lang must miss cache and never forward unsupported lang=ja to Photon.
            res_ja = self.client.get("/api/places/search?q=Tokyo%20Tower&lang=ja")
            self.assertEqual(res_ja.status_code, 200, res_ja.text)
            self.assertEqual(res_ja.json()["lang"], "ja")
            self.assertEqual(calls[0][1]["accept-language"], "ja,en,ko")
            self.assertNotIn("lang", calls[1][1])

        self.assertEqual(self.client.get("/api/places/search?q=Tokyo&lang=korean").status_code, 400)

    def test_search_places_photon_fallback_for_foreign_poi(self):
        def fake_get(url, **kwargs):
            if "nominatim" in url:
                return _mock_json_response([])
            if "photon.komoot.io" in url:
                return _mock_json_response(
                    {
                        "features": [
                            {
                                "geometry": {"coordinates": [139.702262, 35.658286]},
                                "properties": {
                                    "name": "Shibuya Sky",
                                    "city": "渋谷区",
                                    "state": "東京都",
                                    "country": "日本",
                                    "osm_value": "viewpoint",
                                },
                            }
                        ]
                    }
                )
            raise AssertionError(f"unexpected url: {url}")

        with patch.object(weather.requests, "get", side_effect=fake_get):
            res = self.client.get("/api/places/search?q=Shibuya%20Sky")
            self.assertEqual(res.status_code, 200, res.text)
            places = res.json()["places"]
            self.assertEqual(len(places), 1)
            self.assertEqual(places[0]["name"], "Shibuya Sky")
            self.assertEqual(places[0]["display_name"], "Shibuya Sky, 渋谷区, 東京都, 日本")
            self.assertEqual(places[0]["latitude"], 35.658286)
            self.assertEqual(places[0]["longitude"], 139.702262)

    def test_search_places_wikipedia_direct_and_bridge_for_korean_foreign_landmarks(self):
        def fake_get_direct(url, **kwargs):
            if "wikipedia.org" in url:
                return _mock_json_response(
                    {
                        "query": {
                            "pages": {
                                "1": {
                                    "index": 1,
                                    "title": "도쿄 디즈니랜드",
                                    "coordinates": [{"lat": 35.632778, "lon": 139.880556}],
                                    "langlinks": [{"lang": "en", "*": "Tokyo Disneyland"}],
                                    "description": "일본의 테마파크",
                                }
                            }
                        }
                    }
                )
            return _mock_json_response([] if "nominatim" in url else {"features": [], "results": []})

        with patch.object(weather.requests, "get", side_effect=fake_get_direct):
            res = self.client.get("/api/places/search?q=%EB%8F%84%EC%BF%84%20%EB%94%94%EC%A6%88%EB%8B%88%EB%9E%9C%EB%93%9C")
            self.assertEqual(res.status_code, 200, res.text)
            places = res.json()["places"]
            self.assertEqual(len(places), 1)
            self.assertEqual(places[0]["name"], "도쿄 디즈니랜드")
            self.assertIn("Tokyo Disneyland", places[0]["display_name"])
            self.assertEqual(places[0]["latitude"], 35.632778)

        weather.clear_caches()

        def fake_get_bridge(url, **kwargs):
            params = kwargs.get("params", {})
            if "wikipedia.org" in url:
                return _mock_json_response(
                    {
                        "query": {
                            "pages": {
                                "10": {
                                    "index": 1,
                                    "title": "SHIBUYA SKY",
                                }
                            }
                        }
                    }
                )
            if "photon.komoot.io" in url and params.get("q") == "SHIBUYA SKY":
                return _mock_json_response(
                    {
                        "features": [
                            {
                                "geometry": {"coordinates": [139.702262, 35.658286]},
                                "properties": {"name": "Shibuya Sky", "country": "日本"},
                            }
                        ]
                    }
                )
            return _mock_json_response([] if "nominatim" in url else {"features": [], "results": []})

        with patch.object(weather.requests, "get", side_effect=fake_get_bridge):
            res = self.client.get("/api/places/search?q=%EC%8B%9C%EB%B6%80%EC%95%BC%20%EC%8A%A4%EC%B9%B4%EC%9D%B4")
            self.assertEqual(res.status_code, 200, res.text)
            places = res.json()["places"]
            self.assertEqual(len(places), 1)
            self.assertEqual(places[0]["name"], "SHIBUYA SKY")
            self.assertEqual(places[0]["latitude"], 35.658286)

    def test_search_places_fallback_to_open_meteo(self):
        meteo_response = _mock_json_response(
            {
                "results": [
                    {
                        "name": "도쿄",
                        "admin1": "도쿄도",
                        "country": "일본",
                        "latitude": 35.6895,
                        "longitude": 139.6917,
                    }
                ]
            }
        )

        def fake_get(url, **kwargs):
            if "nominatim" in url or "photon" in url:
                raise requests.Timeout("timeout")
            return meteo_response

        with patch.object(weather.requests, "get", side_effect=fake_get):
            res = self.client.get("/api/places/search?q=도쿄")
            self.assertEqual(res.status_code, 200, res.text)
            places = res.json()["places"]
            self.assertEqual(len(places), 1)
            self.assertEqual(places[0]["name"], "도쿄")
            self.assertEqual(places[0]["display_name"], "도쿄, 도쿄도, 일본")

    def test_search_places_upstream_failure_and_validation(self):
        with patch.object(
            weather.requests,
            "get",
            side_effect=requests.ConnectionError("secret upstream host"),
        ):
            res = self.client.get("/api/places/search?q=제주")
            self.assertEqual(res.status_code, 503)
            self.assertNotIn("secret upstream host", res.text)

        self.assertEqual(self.client.get("/api/places/search?q=   ").status_code, 400)
        self.assertEqual(self.client.get("/api/places/search?q=").status_code, 422)

    def test_weather_by_coords_current_and_scheduled_day_and_cache(self):
        forecast_response = _mock_json_response(
            {
                "timezone": "Asia/Seoul",
                "current": {
                    "time": "2026-12-15T19:00",
                    "temperature_2m": 11.4,
                    "apparent_temperature": 9.8,
                    "relative_humidity_2m": 62,
                    "precipitation": 0.0,
                    "wind_speed_10m": 12.3,
                    "weather_code": 1,
                    "is_day": 0,
                },
                "daily": {
                    "time": ["2026-12-15", "2026-12-16"],
                    "weather_code": [1, 61],
                    "temperature_2m_max": [14.0, 12.0],
                    "temperature_2m_min": [6.0, 5.0],
                    "precipitation_probability_max": [10, 80],
                    "precipitation_sum": [0.0, 4.2],
                },
                "hourly": {
                    "time": [
                        "2026-12-15T09:00",
                        "2026-12-15T12:00",
                        "2026-12-16T09:00",
                        "2026-12-16T15:00",
                    ],
                    "temperature_2m": [8.5, 13.0, 7.0, 11.2],
                    "apparent_temperature": [7.0, 12.0, 5.5, 9.8],
                    "relative_humidity_2m": [65, 55, 85, 78],
                    "precipitation_probability": [10, 15, 75, 80],
                    "precipitation": [0.0, 0.0, 1.2, 2.5],
                    "weather_code": [1, 0, 61, 63],
                    "wind_speed_10m": [8.0, 10.5, 14.0, 16.0],
                },
            }
        )

        with patch.object(weather.requests, "get", return_value=forecast_response) as mock_get:
            res = self.client.get("/api/weather?lat=33.458&lon=126.942&date=2026-12-16")
            self.assertEqual(res.status_code, 200, res.text)
            payload = res.json()["weather"]
            self.assertEqual(payload["current"]["weather_desc"], "대체로 맑음")
            self.assertEqual(payload["current"]["temperature"], 11.4)
            self.assertEqual(payload["scheduled_day"]["date"], "2026-12-16")
            self.assertEqual(payload["scheduled_day"]["weather_desc"], "비 (약함)")
            self.assertEqual(payload["scheduled_day"]["precipitation_probability_max"], 80)
            self.assertEqual(payload["hourly_date"], "2026-12-16")
            self.assertFalse(payload["hourly_is_fallback"])
            self.assertEqual(len(payload["hourly"]), 2)
            self.assertEqual(payload["hourly"][0]["time"], "09:00")
            self.assertEqual(payload["hourly"][0]["temperature"], 7.0)
            self.assertEqual(payload["hourly"][1]["weather_desc"], "비 (보통)")
            self.assertEqual(payload["hourly"][1]["precipitation_probability"], 80)

            # Out-of-range date should succeed with scheduled_day=None and fallback hourly to current day.
            res2 = self.client.get("/api/weather?lat=33.458&lon=126.942&date=2027-05-01")
            self.assertEqual(res2.status_code, 200)
            payload2 = res2.json()["weather"]
            self.assertIsNone(payload2["scheduled_day"])
            self.assertEqual(payload2["hourly_date"], "2026-12-15")
            self.assertTrue(payload2["hourly_is_fallback"])
            self.assertEqual(len(payload2["hourly"]), 2)
            self.assertEqual(payload2["hourly"][0]["temperature"], 8.5)
            self.assertEqual(mock_get.call_count, 1)

    def test_weather_validation_and_upstream_error(self):
        self.assertEqual(self.client.get("/api/weather?lat=95&lon=127").status_code, 422)
        self.assertEqual(
            self.client.get("/api/weather?lat=33.4&lon=126.9&date=2026/12/15").status_code,
            400,
        )

        with patch.object(
            weather.requests,
            "get",
            side_effect=requests.Timeout("internal forecast debug"),
        ):
            res = self.client.get("/api/weather?lat=33.4&lon=126.9")
            self.assertEqual(res.status_code, 503)
            self.assertNotIn("internal forecast debug", res.text)


if __name__ == "__main__":
    unittest.main()
