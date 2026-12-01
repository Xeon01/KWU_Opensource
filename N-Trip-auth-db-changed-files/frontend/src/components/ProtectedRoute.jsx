import { Navigate, Outlet } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext.jsx';
import { useDemo } from '../contexts/DemoContext.jsx';
import { PATHS } from '../routes/paths.js';

// Navigation UX only. Never rely on this for server-side authorization.
export default function ProtectedRoute() {
  const { user, status, refresh } = useAuth();
  const { demoName } = useDemo();
  if (status === 'loading') return <p role="status">로그인 상태를 확인하고 있습니다…</p>;
  if (status === 'error' && !demoName) return <div role="alert">인증 서버에 연결할 수 없습니다. <button type="button" onClick={() => refresh({ initial: true })}>다시 확인</button> <a href={PATHS.login}>로그인 화면으로</a></div>;
  if (user || demoName) return <Outlet />;
  return <Navigate to={PATHS.login} replace />;
}
