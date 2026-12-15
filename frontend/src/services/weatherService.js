import { request } from './apiClient.js';

function validatePlace(entry) {
  if (
    !entry ||
    typeof entry !== 'object' ||
    typeof entry.name !== 'string' ||
    !entry.name.trim() ||
    !Number.isFinite(entry.latitude) ||
    !Number.isFinite(entry.longitude)
  ) {
    throw new Error('장소 검색 응답 형식이 올바르지 않습니다.');
  }
  return {
    name: entry.name.trim(),
    display_name: typeof entry.display_name === 'string' && entry.display_name.trim()
      ? entry.display_name.trim()
      : entry.name.trim(),
    latitude: entry.latitude,
    longitude: entry.longitude,
    category: typeof entry.category === 'string' ? entry.category : 'place',
  };
}

export function createWeatherService(client = request) {
  return {
    async searchPlaces(query, { limit = 6, lang = 'auto', signal } = {}) {
      const cleaned = String(query ?? '').trim();
      if (!cleaned) {
        throw new Error('검색할 장소 이름을 입력해 주세요.');
      }
      const params = new URLSearchParams({ q: cleaned, limit: String(limit) });
      const cleanLang = String(lang ?? 'auto').trim().toLowerCase();
      if (cleanLang && cleanLang !== 'auto') {
        params.set('lang', cleanLang);
      }
      const data = await client(`/api/places/search?${params}`, { signal });
      if (!Array.isArray(data?.places)) {
        throw new Error('장소 검색 응답 형식이 올바르지 않습니다.');
      }
      return data.places.map(validatePlace);
    },

    async getWeatherByCoords(lat, lon, { date, signal } = {}) {
      if (!Number.isFinite(lat) || !Number.isFinite(lon)) {
        throw new Error('위도와 경도 값이 올바르지 않습니다.');
      }
      const params = new URLSearchParams({ lat: String(lat), lon: String(lon) });
      if (date) {
        params.set('date', String(date));
      }
      const data = await client(`/api/weather?${params}`, { signal });
      if (!data?.weather || typeof data.weather.current !== 'object' || data.weather.current === null) {
        throw new Error('날씨 응답 형식이 올바르지 않습니다.');
      }
      return data.weather;
    },
  };
}

const defaultService = createWeatherService();

export const searchPlaces = defaultService.searchPlaces;
export const getWeatherByCoords = defaultService.getWeatherByCoords;
