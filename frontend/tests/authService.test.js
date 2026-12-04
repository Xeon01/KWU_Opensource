import test from 'node:test';
import assert from 'node:assert/strict';
import { createAuthService } from '../src/services/authService.js';
import { ApiError } from '../src/services/apiClient.js';

const user = { user_id: 7, user_name: '여행자', user_email: 'traveler@example.com' };
const response = { user };
const credentials = { email: ' traveler@example.com ', password: 'test-passphrase-123' };

test('login posts the exact JSON contract and includes cookies', async () => {
  const calls = [];
  const auth = createAuthService(async (...args) => { calls.push(args); return response; });
  assert.deepEqual(await auth.signIn(credentials), user);
  assert.deepEqual(calls, [['/api/auth/login', { method: 'POST', body: JSON.stringify({ email: user.user_email, password: credentials.password }), credentials: 'include' }]]);
});

test('signup maps fields and never sends confirmPassword or arbitrary extra data', async () => {
  const auth = createAuthService(async (path, options) => {
    assert.equal(path, '/api/auth/signup');
    assert.equal(options.method, 'POST');
    assert.equal(options.credentials, 'include');
    assert.deepEqual(JSON.parse(options.body), { name: user.user_name, email: user.user_email, password: credentials.password });
    return response;
  });
  assert.deepEqual(await auth.signUp({ ...credentials, name: ' 여행자 ', confirmPassword: 'ignored', admin: true }), user);
});

test('current user is verified via the real server contract and forwards abort signal', async () => {
  const signal = new AbortController().signal;
  const auth = createAuthService(async (path, options) => {
    assert.equal(path, '/api/auth/me');
    assert.equal(options.credentials, 'include');
    assert.equal(options.signal, signal);
    return response;
  });
  assert.deepEqual(await auth.getCurrentUser({ signal }), user);
});

test('only 401 is the unauthenticated me result; network and DB errors are not success', async () => {
  const anonymous = createAuthService(async () => { throw new ApiError(401); });
  assert.equal(await anonymous.getCurrentUser(), null);
  await assert.rejects(createAuthService(async () => null).getCurrentUser(), /응답 형식/);
  const unavailable = createAuthService(async () => { throw new ApiError(503); });
  await assert.rejects(unavailable.getCurrentUser(), /데이터베이스/);
  const network = createAuthService(async () => { throw new Error('private raw diagnostic'); });
  await assert.rejects(network.getCurrentUser(), error => /서버 연결/.test(error.message) && !error.message.includes('private raw'));
});

test('login never converts authentication failure into success', async () => {
  const auth = createAuthService(async () => { throw new ApiError(401); });
  await assert.rejects(auth.signIn(credentials), /비밀번호/);
});

test('signup reports conflict and rate limit', async () => {
  for (const [code, expected] of [[409, /등록된 이메일/], [429, /너무 많습니다/]]) {
    const auth = createAuthService(async () => { throw new ApiError(code); });
    await assert.rejects(auth.signUp({ ...credentials, name: user.user_name }), expected);
  }
});

test('invalid user JSON never becomes authenticated data', async () => {
  for (const bad of [null, {}, { user: {} }, { user: { ...user, user_id: '7' } }, { user: { ...user, user_id: 0 } }, { user: { ...user, user_email: null } }]) {
    const auth = createAuthService(async () => bad);
    await assert.rejects(auth.signIn(credentials), /응답 형식/);
  }
});

test('extra sensitive response fields are not retained', async () => {
  const auth = createAuthService(async () => ({ user: { ...user, user_password: 'never-use', session_hash: 'never-use' } }));
  assert.deepEqual(await auth.signIn(credentials), user);
});

test('logout calls POST with cookie credentials and propagates failure', async () => {
  const auth = createAuthService(async (path, options) => {
    assert.equal(path, '/api/auth/logout');
    assert.deepEqual(options, { method: 'POST', credentials: 'include' });
    return null;
  });
  assert.equal(await auth.signOut(), undefined);
  const error = createAuthService(async () => { throw new ApiError(503); });
  await assert.rejects(error.signOut(), /데이터베이스/);
});
