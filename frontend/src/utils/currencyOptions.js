// The default settlement currency is KRW. Same-currency payments need no external FX rate.
export const SETTLEMENT_CURRENCY = 'KRW';
const localOption = { code: SETTLEMENT_CURRENCY, name: '대한민국 원 (정산 통화)' };

export function normalizeCurrencies(payload) {
  if (!Array.isArray(payload?.currencies) || !payload.currencies.length) {
    throw new Error('지원 통화 목록의 응답 형식이 올바르지 않습니다.');
  }
  const result = new Map();
  for (const entry of payload.currencies) {
    if (typeof entry?.code !== 'string' || !/^[A-Za-z]{3}$/.test(entry.code.trim()) ||
        typeof entry.name !== 'string' || !entry.name.trim()) {
      throw new Error('지원 통화 목록의 응답 형식이 올바르지 않습니다.');
    }
    const code = entry.code.trim().toUpperCase();
    const name = entry.name.trim();
    if (result.has(code) && result.get(code) !== name) {
      throw new Error('지원 통화 목록의 응답 형식이 올바르지 않습니다.');
    }
    result.set(code, name);
  }
  return [...result].sort(([a], [b]) => a.localeCompare(b)).map(([code, name]) => ({ code, name }));
}

export function canSubmitCurrency(code, status, currencies) {
  return code === SETTLEMENT_CURRENCY ||
    (status === 'ready' && currencies.some((entry) => entry.code === code));
}

export function currencySelectOptions(status, currencies, selected) {
  const supported = status === 'ready' ? currencies : [];
  const options = [supported.find((entry) => entry.code === SETTLEMENT_CURRENCY) || localOption,
    ...supported.filter((entry) => entry.code !== SETTLEMENT_CURRENCY)]
    .map(({ code, name }) => ({ value: code, label: `${code} · ${name}` }));
  // Never silently replace a user's previous foreign-currency choice with KRW.
  if (selected && !options.some((option) => option.value === selected)) {
    options.push({ value: selected, label: `${selected} · 지원 여부 미확인`, disabled: true });
  }
  return options;
}
