import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { getCurrentUser, signIn, signOut, startDemo, switchDemo } from '../services/authService.js';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [status, setStatus] = useState('loading');
  const revision = useRef(0);
  const busy = useRef(false);
  const refresh = useCallback(async ({ initial = false } = {}) => {
    if (busy.current) return;
    const current = ++revision.current;
    if (initial) setStatus('loading');
    try {
      const account = await getCurrentUser();
      if (current !== revision.current) return;
      setUser(account);
      setStatus('ready');
    } catch {
      if (current !== revision.current) return;
      setUser(null);
      setStatus('error');
    }
  }, []);

  useEffect(() => {
    refresh({ initial: true });
    // Recheck periodically and when returning to a tab; server remains authoritative.
    const recheck = () => { if (document.visibilityState === 'visible') refresh(); };
    const timer = setInterval(recheck, 60000);
    window.addEventListener('focus', recheck);
    return () => { ++revision.current; clearInterval(timer); window.removeEventListener('focus', recheck); };
  }, [refresh]);

  const authenticate = useCallback(async (operation) => {
    if (busy.current) throw new Error('인증 요청을 처리 중입니다.');
    busy.current = true;
    ++revision.current;
    try {
      await operation();
      const account = await getCurrentUser();
      if (!account) throw new Error('로그인 쿠키를 확인할 수 없습니다. 프론트엔드와 API의 호스트 이름을 확인해 주세요.');
      setUser(account);
      setStatus('ready');
      return account;
    } catch (err) {
      // A failed request may still have rotated a cookie. Recheck while retaining
      // the operation lock, so another login/logout cannot race this recovery.
      try {
        const account = await getCurrentUser();
        setUser(account);
        setStatus('ready');
      } catch {
        setUser(null);
        setStatus('error');
      }
      throw err;
    } finally { busy.current = false; }
  }, []);

  const login = useCallback(credentials => authenticate(() => signIn(credentials)), [authenticate]);
  const enterDemo = useCallback(() => authenticate(startDemo), [authenticate]);
  const changeDemoTraveler = useCallback(() => authenticate(switchDemo), [authenticate]);

  const logout = useCallback(async () => {
    if (busy.current) throw new Error('인증 요청을 처리 중입니다.');
    busy.current = true;
    ++revision.current;
    try {
      await signOut();
      setUser(null);
      setStatus('ready');
    } finally { busy.current = false; }
  }, []);

  const value = useMemo(() => ({ user, status, login, logout, refresh, enterDemo, changeDemoTraveler }), [user, status, login, logout, refresh, enterDemo, changeDemoTraveler]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error('useAuth must be called inside AuthProvider');
  return value;
}
