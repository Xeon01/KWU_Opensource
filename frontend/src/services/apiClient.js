/**
 * Common transport layer. Do not assume endpoint paths without a backend API contract.
 * Feature owners may import request() after agreeing on API paths and schemas.
 */
const BASE_URL = (import.meta.env?.VITE_API_BASE_URL || '').replace(/\/$/, '');

const DEMO_KEY = 'ntrip-demo-mode';
let demoMode = false;
try { demoMode = sessionStorage.getItem(DEMO_KEY) === '1'; } catch { /* storage unavailable */ }

export function isDemoMode() { return demoMode; }
export function setDemoMode(enabled) {
  demoMode = Boolean(enabled);
  try {
    if (demoMode) sessionStorage.setItem(DEMO_KEY, '1');
    else sessionStorage.removeItem(DEMO_KEY);
  } catch { /* in-memory fallback */ }
}

export class ApiError extends Error {
  constructor(status) {
    super(`요청을 처리하지 못했습니다. (${status})`);
    this.status = status;
  }
}

export async function request(path, { headers, ...options } = {}) {
  if (!BASE_URL) {
    throw new Error('백엔드 API 주소가 설정되지 않았습니다. frontend/.env.example을 확인해 주세요.');
  }
  if (typeof path !== 'string' || !path.startsWith('/')) {
    throw new Error('API 경로는 /로 시작해야 합니다.');
  }
  const response = await fetch(`${BASE_URL}${path}`, {
    ...options,
    headers: { ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...headers, ...(demoMode ? { 'X-NTrip-Demo': '1' } : {}) },
  });
  if (!response.ok) {
    // Do not expose raw server error bodies in user-facing messages.
    throw new ApiError(response.status);
  }
  if (response.status === 204) return null;
  return response.json();
}
