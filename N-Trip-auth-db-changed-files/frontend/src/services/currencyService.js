import { request } from './apiClient.js';
import { normalizeCurrencies } from '../utils/currencyOptions.js';

export async function getCurrencies({ signal } = {}) {
  return normalizeCurrencies(await request('/api/currencies', { signal }));
}
