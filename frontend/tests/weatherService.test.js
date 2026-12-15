import test from 'node:test';
import assert from 'node:assert/strict';
import { createWeatherService } from '../src/services/weatherService.js';

test('searchPlaces encodes query and validates coordinates', async () => {
  const signal = new AbortController().signal;
  const service = createWeatherService(async (path, options) => {
    assert.equal(path, '/api/places/search?q=%EC%84%B1%EC%82%B0%EC%9D%BC%EC%B6%9C%EB%B4%89&limit=4');
    assert.equal(options.signal, signal);
    return {
      places: [
        {
          name: ' 성산일출봉 ',
          display_name: '성산일출봉, 서귀포시',
          latitude: 33.458056,
          longitude: 126.9425,
          category: 'peak',
        },
      ],
    };
  });

  const places = await service.searchPlaces(' 성산일출봉 ', { limit: 4, signal });
  assert.deepEqual(places, [
    {
      name: '성산일출봉',
      display_name: '성산일출봉, 서귀포시',
      latitude: 33.458056,
      longitude: 126.9425,
      category: 'peak',
    },
  ]);
});

test('searchPlaces sends explicit foreign language parameter and omits auto', async () => {
  const seen = [];
  const service = createWeatherService(async (path) => {
    seen.push(path);
    return {
      places: [
        {
          name: 'Tokyo Tower',
          display_name: 'Tokyo Tower, Japan',
          latitude: 35.65858,
          longitude: 139.745433,
          category: 'tower',
        },
      ],
    };
  });

  await service.searchPlaces('Tokyo Tower', { lang: 'en' });
  await service.searchPlaces('Tokyo Tower', { lang: 'auto' });
  assert.deepEqual(seen, [
    '/api/places/search?q=Tokyo+Tower&limit=6&lang=en',
    '/api/places/search?q=Tokyo+Tower&limit=6',
  ]);
});

test('searchPlaces rejects blank query or malformed place payload', async () => {
  const service = createWeatherService(async () => ({ places: [{ name: 'A', latitude: 'bad' }] }));
  await assert.rejects(service.searchPlaces('   '), /장소 이름/);
  await assert.rejects(service.searchPlaces('제주'), /응답 형식/);
});

test('getWeatherByCoords passes coordinates and optional date', async () => {
  const service = createWeatherService(async (path) => {
    assert.equal(path, '/api/weather?lat=33.458&lon=126.942&date=2026-12-16');
    return {
      weather: {
        current: { temperature: 11.4, weather_desc: '맑음', weather_icon: '☀️' },
        scheduled_day: { date: '2026-12-16', temp_min: 5, temp_max: 12 },
      },
    };
  });

  const result = await service.getWeatherByCoords(33.458, 126.942, { date: '2026-12-16' });
  assert.equal(result.current.temperature, 11.4);
  assert.equal(result.scheduled_day.date, '2026-12-16');
});

test('getWeatherByCoords rejects invalid coordinates or response', async () => {
  const service = createWeatherService(async () => ({ weather: {} }));
  await assert.rejects(service.getWeatherByCoords(NaN, 127), /위도와 경도/);
  await assert.rejects(service.getWeatherByCoords(33.4, 126.9), /응답 형식/);
});
