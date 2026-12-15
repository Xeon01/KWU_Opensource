import { request } from './apiClient.js';
import { normalizeCurrencies } from '../utils/currencyOptions.js';

export async function getCurrencies({ signal } = {}) {
  return normalizeCurrencies(await request('/api/currencies', { signal }));
}

export function getExchangeRate(base, quote, { date, signal } = {}) {
  const params = new URLSearchParams({
    base: String(base ?? '').trim().toUpperCase(),
    quote: String(quote ?? '').trim().toUpperCase(),
  });
  if (date) {
    params.set('date', String(date).trim());
  }
  return request(`/api/currencies/rate?${params}`, { signal });
}
