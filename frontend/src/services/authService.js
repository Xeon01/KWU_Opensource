import { request, isDemoMode, setDemoMode } from './apiClient.js';

const messages = {
  400: '입력값을 확인해 주세요.',
  401: '이메일 또는 비밀번호가 올바르지 않습니다.',
  403: '요청 출처가 허용되지 않았습니다. 서버 설정을 확인해 주세요.',
  409: '이미 등록된 이메일입니다.',
  422: '입력값을 확인해 주세요.',
  429: '요청이 너무 많습니다. 잠시 후 다시 시도해 주세요.',
  503: '인증 데이터베이스를 사용할 수 없습니다.',
};

// Dependency injection permits transport contract tests without browser/Vite.
export function createAuthService(transport = request) {
  const anonymous = Symbol('anonymous');
  async function call(path, options = {}) {
    try {
      return await transport(`/api/auth/${path}`, { ...options, credentials: 'include' });
    } catch (err) {
      if (path === 'me' && err?.status === 401) return anonymous;
      if (messages[err?.status]) throw new Error(messages[err.status]);
      throw new Error('인증 요청에 실패했습니다. 서버 연결을 확인해 주세요.');
    }
  }
  function account(response) {
    const user = response?.user;
    if (!user || !Number.isInteger(user.user_id) || user.user_id <= 0 ||
        typeof user.user_name !== 'string' || !user.user_name ||
        typeof user.user_email !== 'string' || !user.user_email) {
      throw new Error('서버 인증 응답 형식이 올바르지 않습니다.');
    }
    // Never retain any extra fields from the server.
    return { user_id: user.user_id, user_name: user.user_name, user_email: user.user_email, is_demo: user.is_demo === true };
  }
  return {
    async signIn({ email, password }) {
      setDemoMode(false);
      return account(await call('login', { method: 'POST', body: JSON.stringify({ email: email.trim(), password }) }));
    },
    async signUp({ name, email, password }) {
      setDemoMode(false);
      return account(await call('signup', { method: 'POST', body: JSON.stringify({ name: name.trim(), email: email.trim(), password }) }));
    },
    async startDemo() {
      const previous = isDemoMode();
      setDemoMode(true);
      try { return account(await call('demo/start', { method: 'POST' })); }
      catch (err) { setDemoMode(previous); throw err; }
    },
    async switchDemo() {
      return account(await call('demo/switch', { method: 'POST' }));
    },
    async signOut() {
      await call('logout', { method: 'POST' });
      setDemoMode(false);
    },
    async getCurrentUser({ signal } = {}) {
      const result = await call('me', { signal });
      return result === anonymous ? null : account(result);
    },
  };
}

export const { signIn, signUp, signOut, getCurrentUser, startDemo, switchDemo } = createAuthService();
