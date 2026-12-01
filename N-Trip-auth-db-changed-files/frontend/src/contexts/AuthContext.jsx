import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { getCurrentUser, signIn, signOut } from '../services/authService.js';
import { useDemo } from './DemoContext.jsx';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const { exitDemo } = useDemo();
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
      if (account) exitDemo();
      setUser(account);
      setStatus('ready');
    } catch {
      if (current !== revision.current) return;
      setUser(null);
      setStatus('error');
    }
  }, [exitDemo]);

  useEffect(() => {
    refresh({ initial: true });
    // Recheck periodically and when returning to a tab; server remains authoritative.
    const recheck = () => { if (document.visibilityState === 'visible') refresh(); };
    const timer = setInterval(recheck, 60000);
    window.addEventListener('focus', recheck);
    return () => { ++revision.current; clearInterval(timer); window.removeEventListener('focus', recheck); };
  }, [refresh]);

  const login = useCallback(async (credentials) => {
    if (busy.current) throw new Error('인증 요청을 처리 중입니다.');
    busy.current = true;
    ++revision.current;
    try {
      await signIn(credentials);
      const account = await getCurrentUser();
      if (!account) throw new Error('로그인 쿠키를 확인할 수 없습니다. 프론트엔드와 API의 호스트 이름을 확인해 주세요.');
      if (account) exitDemo();
      setUser(account);
      setStatus('ready');
      return account;
    } catch (err) {
      // A failed request may still have rotated a cookie. Recheck while retaining
      // the operation lock, so another login/logout cannot race this recovery.
      try {
        const account = await getCurrentUser();
        if (account) exitDemo();
        setUser(account);
        setStatus('ready');
      } catch {
        setUser(null);
        setStatus('error');
      }
      throw err;
    } finally { busy.current = false; }
  }, [exitDemo]);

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

  const value = useMemo(() => ({ user, status, login, logout, refresh }), [user, status, login, logout, refresh]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error('useAuth must be called inside AuthProvider');
  return value;
}
