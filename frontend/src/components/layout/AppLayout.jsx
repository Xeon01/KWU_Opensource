import { useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate, Link } from 'react-router-dom';
import {
  LayoutDashboard, MapPin, CalendarDays, Receipt, ArrowLeftRight,
  ChartNoAxesColumn, Plus, Menu, X, ChevronRight, Compass, LogOut,
  CircleHelp, UserRound, ArrowUpRight, UsersRound, Repeat2,
} from 'lucide-react';
import Brand from './Brand.jsx';
import { PATHS } from '../../routes/paths.js';
import { useAuth } from '../../contexts/AuthContext.jsx';

const navigation = [
  { title: '대시보드', icon: LayoutDashboard, href: PATHS.dashboard, end: true },
  { title: '내 여행', icon: Compass, href: PATHS.trips, end: true },
];

function buildTripNavigation(tripId) {
  return [
    { title: '여행 상세', icon: UsersRound, href: PATHS.trip(tripId), end: true },
    { title: '일정 관리', icon: CalendarDays, href: PATHS.schedule(tripId) },
    { title: '장소 / 지도', icon: MapPin, href: PATHS.places(tripId) },
    { title: '지출 내역', icon: Receipt, href: PATHS.expenses(tripId) },
    { title: '자동 정산', icon: ArrowLeftRight, href: PATHS.settlement(tripId) },
    { title: '통계 보기', icon: ChartNoAxesColumn, href: PATHS.statistics(tripId) },
  ];
}

function NavigationLink({ title, icon: Icon, href, end, onNavigate }) {
  return (
    <NavLink end={end} to={href} className={({ isActive }) => `side-link${isActive ? ' side-link--active' : ''}`} onClick={onNavigate}>
      <Icon size={19} strokeWidth={1.8} aria-hidden="true" />
      <span>{title}</span>
      <ChevronRight className="side-link__chevron" size={15} aria-hidden="true" />
    </NavLink>
  );
}

export default function AppLayout() {
  const { user, logout, changeDemoTraveler } = useAuth();
  const navigate = useNavigate();
  const [logoutError, setLogoutError] = useState('');
  const [loggingOut, setLoggingOut] = useState(false);
  async function leave() {
    if (loggingOut) return;
    setLoggingOut(true);
    setLogoutError('');
    try {
      if (user) await logout();
      navigate(PATHS.login, { replace: true });
    } catch (err) { setLogoutError(err.message || '로그아웃에 실패했습니다.'); }
    finally { setLoggingOut(false); }
  }
  const [switching, setSwitching] = useState(false);
  async function switchTraveler() {
    if (switching || loggingOut) return;
    setSwitching(true);
    setLogoutError('');
    try {
      await changeDemoTraveler();
      navigate(PATHS.dashboard, { replace: true });
      setMenuOpen(false);
    } catch (err) { setLogoutError(err.message || '여행자 전환에 실패했습니다.'); }
    finally { setSwitching(false); }
  }
  const [menuOpen, setMenuOpen] = useState(false);
  const location = useLocation();
  useEffect(() => { setMenuOpen(false); }, [location.pathname]);

  const tripMatch = location.pathname.match(/^\/trips\/([^/]+)/);
  const routeTripId = tripMatch ? decodeURIComponent(tripMatch[1]) : null;
  const activeTripId = routeTripId && /^[1-9][0-9]*$/.test(routeTripId) ? routeTripId : null;
  const tripNavigation = activeTripId ? buildTripNavigation(activeTripId) : [];

  return (
    <div className="app-shell">
      {menuOpen && <button className="sidebar-scrim" aria-label="탐색 메뉴 닫기" onClick={() => setMenuOpen(false)} />}
      <aside className={`sidebar${menuOpen ? ' sidebar--open' : ''}`} aria-label="주요 탐색 메뉴">
        <div className="sidebar__top">
          <Brand />
          <button type="button" className="icon-button sidebar__close" aria-label="탐색 메뉴 닫기" onClick={() => setMenuOpen(false)}><X size={20} /></button>
        </div>
        <div className="sidebar__nav-wrap">
          <p className="sidebar__label">WORKSPACE</p>
          <nav className="sidebar__nav" aria-label="워크스페이스">
            {navigation.map((item) => <NavigationLink key={item.href} {...item} onNavigate={() => setMenuOpen(false)} />)}
          </nav>
          {activeTripId && <>
            <div className="sidebar__separator" />
            <div className="sidebar__group-heading">
              <p className="sidebar__label">
                여행 메뉴
              </p>
              <Link className="sidebar__small-add" to={PATHS.trips} aria-label="여행 관리 페이지로 이동"><Plus size={16} /></Link>
            </div>
            <nav className="sidebar__nav" aria-label="여행 기능">
              {tripNavigation.map((item) => <NavigationLink key={item.href} {...item} onNavigate={() => setMenuOpen(false)} />)}
            </nav>
          </>}
          <div className="sidebar__tip">
            <span className="sidebar__tip-icon"><Compass size={20} /></span>
            <strong>여행 준비도 한곳에서</strong>
            <p>일정과 지출을 함께 관리하는 N-Trip을 만나보세요.</p>
            <Link to={PATHS.trips}>여행 둘러보기 <ArrowUpRight size={15} /></Link>
          </div>
        </div>
        <div className="sidebar__bottom">
          <div className="sidebar__help"><CircleHelp size={17} /> <span>참여 중인 여행은 내 여행에서 확인하세요</span></div>
          {user?.is_demo && <button className="demo-switch" type="button" onClick={switchTraveler} disabled={switching || loggingOut}>
            <Repeat2 size={18} /> {switching ? '전환 중…' : '여행자 전환 (1 → 2 → 3)'}
          </button>}
          <div className="sidebar__profile">
            <span className="profile-avatar"><UserRound size={19} /></span>
            <span className="sidebar__profile-copy"><strong>{user?.user_name}</strong><small>{user?.is_demo ? "데모 모드" : "계정 로그인 중"}</small></span>
            <button type="button" className="profile-action" onClick={leave} disabled={loggingOut || switching} title="로그아웃" aria-label="로그아웃"><LogOut size={19} /></button>
          </div>
        </div>
      </aside>
      <div className="app-main">
        <header className="topbar">
          <div className="topbar__left">
            <button type="button" className="icon-button topbar__menu" aria-label="탐색 메뉴 열기" aria-expanded={menuOpen} onClick={() => setMenuOpen(true)}><Menu size={22} /></button>
            <span className="topbar__crumb">내 워크스페이스</span><ChevronRight size={15} className="topbar__chevron" aria-hidden="true" /><span className="topbar__current">N-Trip</span>
          </div>
          <div className="topbar__right">
            <span className="topbar__demo"><span /> {user?.is_demo ? "DEMO MODE" : "ACCOUNT"}</span>
            <span className="topbar__avatar" aria-label={user ? user.user_name : '게스트 사용자'}><UserRound size={20} /></span>
          </div>
        </header>
        <main className="app-content" id="main-content">{logoutError && <p role="alert">{logoutError}</p>}<Outlet key={`${user?.is_demo}-${user?.user_id}`} /></main>
        <footer className="app-footer"><span>© 2026 N-Trip</span><span>KWU Opensource · N-Trip 여행 플래너</span></footer>
      </div>
      <nav className="mobile-tabs" aria-label="모바일 주요 메뉴">
        <NavLink to={PATHS.dashboard} className={({ isActive }) => isActive ? 'mobile-tabs__active' : ''}><LayoutDashboard size={20} /><span>홈</span></NavLink>
        <NavLink to={PATHS.trips} className={({ isActive }) => isActive ? 'mobile-tabs__active' : ''}><Compass size={20} /><span>여행</span></NavLink>
        {activeTripId && <>
          <NavLink to={PATHS.expenses(activeTripId)} className={({ isActive }) => isActive ? 'mobile-tabs__active' : ''}><Receipt size={20} /><span>지출</span></NavLink>
          <NavLink to={PATHS.settlement(activeTripId)} className={({ isActive }) => isActive ? 'mobile-tabs__active' : ''}><ArrowLeftRight size={20} /><span>정산</span></NavLink>
        </>}
      </nav>
    </div>
  );
}
