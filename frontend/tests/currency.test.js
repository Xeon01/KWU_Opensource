import test from 'node:test';
import assert from 'node:assert/strict';
import { normalizeCurrencies, canSubmitCurrency, currencySelectOptions } from '../src/utils/currencyOptions.js';

const raw = { currencies: [{ code: ' usd ', name: ' Dollar ' }, { code: 'JPY', name: 'Yen' }, { code: 'KRW', name: 'Won' }, { code: 'EUR', name: 'Euro' }, { code: 'USD', name: 'Dollar' }] };
const currencies = normalizeCurrencies(raw);

test('normalizes, sorts and deduplicates provider results', () => {
  assert.deepEqual(currencies, [{ code: 'EUR', name: 'Euro' }, { code: 'JPY', name: 'Yen' }, { code: 'KRW', name: 'Won' }, { code: 'USD', name: 'Dollar' }]);
});

test('rejects empty and malformed catalogue or conflicting duplicate', () => {
  for (const invalid of [null, {}, { currencies: [] }, { currencies: [null] }, { currencies: [{ code: 'US', name: 'Dollar' }] }, { currencies: [{ code: 'USD', name: '' }] }, { currencies: [{ code: 'USD', name: 'A' }, { code: 'usd', name: 'B' }] }]) {
    assert.throws(() => normalizeCurrencies(invalid));
  }
});

test('KRW is first and actual supported USD, JPY and EUR can be selected', () => {
  const options = currencySelectOptions('ready', currencies, 'KRW');
  assert.equal(options[0].value, 'KRW');
  for (const code of ['USD', 'JPY', 'EUR']) {
    assert.equal(canSubmitCurrency(code, 'ready', currencies), true);
    assert.ok(options.some((option) => option.value === code));
  }
});

test('KRW remains available while loading or on failure, with no fabricated foreign options', () => {
  for (const status of ['loading', 'error']) {
    assert.equal(canSubmitCurrency('KRW', status, currencies), true);
    assert.equal(canSubmitCurrency('USD', status, currencies), false);
    assert.deepEqual(currencySelectOptions(status, currencies, 'KRW').map((option) => option.value), ['KRW']);
  }
});

test('unavailable prior selection is preserved and blocked, not silently converted to KRW', () => {
  for (const status of ['loading', 'error', 'ready']) {
    const options = currencySelectOptions(status, currencies, 'ZZZ');
    assert.equal(options.find((option) => option.value === 'ZZZ').disabled, true);
    assert.equal(canSubmitCurrency('ZZZ', status, currencies), false);
  }
});

test('retry success restores a supported previous foreign selection', () => {
  assert.equal(currencySelectOptions('error', currencies, 'USD').find((option) => option.value === 'USD').disabled, true);
  assert.equal(currencySelectOptions('ready', currencies, 'USD').find((option) => option.value === 'USD').disabled, undefined);
  assert.equal(canSubmitCurrency('USD', 'ready', currencies), true);
});

test('same-currency fallback survives a provider list without KRW', () => {
  const options = currencySelectOptions('ready', [{ code: 'USD', name: 'Dollar' }], 'KRW');
  assert.deepEqual(options.map((option) => option.value), ['KRW', 'USD']);
  assert.equal(canSubmitCurrency('KRW', 'ready', []), true);
});
