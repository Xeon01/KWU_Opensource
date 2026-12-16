import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, ArrowUpRight, CalendarDays, CircleDollarSign, Compass, CreditCard, MapPinned, Plus, Receipt, Sparkles, UsersRound, Wallet, Plane, RefreshCw } from 'lucide-react';
import Button from '../../components/ui/Button.jsx';
import Card from '../../components/ui/Card.jsx';
import PageHeader from '../../components/ui/PageHeader.jsx';
import { PATHS } from '../../routes/paths.js';
import { getDashboardSummary } from '../../services/tripService.js';
import { useAuth } from '../../contexts/AuthContext.jsx';

function money(value, currency = 'KRW') {
  return new Intl.NumberFormat('ko-KR', { style: 'currency', currency, maximumFractionDigits: 2 }).format(Number(value) || 0);
}

function DashboardContent({ user }) {
  const [summary, setSummary] = useState(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setError('');
    getDashboardSummary({ signal: controller.signal })
      .then(data => { if (!controller.signal.aborted) setSummary(data); })
      .catch(() => { if (!controller.signal.aborted) setError('대시보드를 불러오지 못했습니다.'); });
    return () => controller.abort();
  }, [user?.user_id, attempt]);

  const trips = summary?.trips || [];
  const first = trips[0];
  const actionPath = PATHS.trips;
  const amounts = Object.entries(summary?.spent_by_currency || {});
  const count = value => summary ? String(value || 0).padStart(2, '0') : '—';
  const quick = [
    ['일정 확인', CalendarDays, 'mint', PATHS.schedule],
    ['지출 기록', Wallet, 'peach', PATHS.expenses],
    ['자동 정산', CreditCard, 'lavender', PATHS.settlement],
    ['장소 · 지도', MapPinned, 'sky', PATHS.places],
  ];
  return <div className="dashboard">
    <div className="dashboard__welcome">
      <PageHeader title={<>반가워요, {user?.user_name}님 <span aria-hidden="true">👋</span></>}
        description={'여행 일정부터 마지막 정산까지 함께 준비해요.'}
        action={<Button to={actionPath} icon={Plus}>{'내 여행 관리'}</Button>} />
    </div>
    <section className="hero-card">
      <div className="hero-card__copy">
        <h2>좋은 여행은<br /><span>쉬운 준비</span>에서 시작돼요.</h2>
        <p>여행 일정과 공동 지출을 한곳에서 관리하고, 소중한 사람들과 여행에만 집중하세요.</p>
        <Button to={actionPath} variant="white" icon={Compass}>{'내 여행 둘러보기'} <ArrowRight size={16} /></Button>
      </div>
      <div className="hero-card__visual" aria-hidden="true">
        <div className="hero-orbit hero-orbit--one" /><div className="hero-orbit hero-orbit--two" />
        <div className="hero-plane"><Plane size={48} strokeWidth={1.5} /></div>
        <div className="dashboard-hero-mark"><Compass size={124} strokeWidth={0.9} /></div>
      </div>
    </section>
    {error && <Card><p role="alert">{error}</p><Button icon={RefreshCw} onClick={() => setAttempt(v => v + 1)}>다시 시도</Button></Card>}
    {!summary && !error && <p role="status">대시보드를 불러오는 중…</p>}
    <section className="stats-grid" aria-label="여행 현황">
      {[
        ['참여 중인 여행', count(summary?.trip_count), '개', Compass, 'mint', `일정 ${count(summary?.total_schedule_count)}건`],
        ['함께하는 인원', count(summary?.total_participants), '명', UsersRound, 'lavender', `동행자 ${count(summary?.companion_count)}명`],
        ['기록된 여행 경비', (summary) ? (amounts.length ? amounts.map(([c,v]) => money(v,c)).join(' + ') : money(0)) : '—', '', CircleDollarSign, 'peach', `지출 ${count(summary?.total_expense_count)}건`]
      ].map(([title,value,unit,Icon,tone,detail]) => <Card className="stat-card" key={title}><div className={`stat-card__icon stat-card__icon--${tone}`}><Icon size={23}/></div><div><span>{title}</span><strong>{value} <small>{unit}</small></strong><p>{detail}</p></div></Card>)}
    </section>
    <section className="dashboard-section">
      <div className="section-heading"><div><h2>빠른 이동</h2><p>{first ? first.trip_name : '여행을 선택하면 기능을 이용할 수 있어요.'}</p></div></div>
      <div className="quick-grid">{quick.map(([title,Icon,tone,path]) => <Link key={title} to={first ? path(first.trip_id) : actionPath} className="quick-card"><span className={`quick-card__icon quick-card__icon--${tone}`}><Icon size={23}/></span><strong>{title}</strong><span className="quick-card__arrow"><ArrowUpRight size={17}/></span></Link>)}</div>
    </section>
    <section className="dashboard-section">
      <div className="section-heading section-heading--row"><h2>참여 중인 여행</h2><Link className="section-heading__link" to={actionPath}>모든 여행 보기 <ArrowRight size={17}/></Link></div>
      {trips.length ? <div className="trip-grid">{trips.map(trip => <Card className="trip-card" key={trip.trip_id}><div className="dashboard-trip-art"><MapPinned size={44} strokeWidth={1.4}/></div><div className="trip-card__body"><h3>{trip.trip_name}</h3><p>{trip.participant_count}명 · 일정 {trip.schedule_count}건 · 지출 {trip.expense_count}건</p><div className="trip-card__budget"><span>총 지출</span><strong>{money(trip.total_spent,trip.settlement_currency)}</strong></div><Link className="trip-card__link" to={PATHS.trip(trip.trip_id)}>여행 자세히 보기 <ArrowUpRight size={17}/></Link></div></Card>)}</div> : <Card><p>{summary ? '등록된 여행이 없습니다.' : '여행 목록을 확인하는 중입니다.'}</p><Button to={actionPath} variant="secondary">{'내 여행 관리'}</Button></Card>}
    </section>
    <section className="dashboard-bottom">
      <Card className="activity-card"><div className="bottom-heading"><h2>최근 활동</h2></div><div className="activity-list">
      {summary?.recent_activity?.length ? summary.recent_activity.map(a => <Link className="activity" key={a.id} to={a.type === 'schedule' ? PATHS.schedule(a.trip_id) : PATHS.expenses(a.trip_id)}><span className={`activity__icon activity__icon--${a.type === 'schedule' ? 'mint' : 'peach'}`}>{a.type === 'schedule' ? <CalendarDays size={19}/> : <Receipt size={19}/>}</span><span className="activity__text"><strong>{a.title}</strong><small>{a.trip_name} · {a.actor} · {a.timestamp.slice(0,16)}</small></span><span className="activity__value">{a.amount != null ? money(a.amount,a.currency) : a.location_name || '일정'}</span></Link>) : <p>표시할 활동이 없습니다.</p>}
      </div></Card>
      <div className="tip-card"><span className="tip-card__icon"><Sparkles size={22}/></span><h2>여행 끝, 정산 걱정도 끝!</h2><p>등록된 지출을 기준으로 자동 정산할 수 있어요.</p><Link to={first ? PATHS.settlement(first.trip_id) : actionPath}>정산 메뉴 보기 <ArrowRight size={17}/></Link></div>
    </section>
  </div>;
}

export default function DashboardPage() {
  const { user } = useAuth();
  return <DashboardContent key={user?.user_id} user={user}/>;
}
