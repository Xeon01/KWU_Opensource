import { useEffect, useState } from 'react';
import { CalendarDays } from 'lucide-react';
import Button from '../../components/ui/Button.jsx';
import Card from '../../components/ui/Card.jsx';
import EmptyState from '../../components/ui/EmptyState.jsx';
import PageHeader from '../../components/ui/PageHeader.jsx';
import { useAuth } from '../../contexts/AuthContext.jsx';
import { demoTrips } from '../../data/demo.js';
import { DEMO_TRIP_ID, PATHS } from '../../routes/paths.js';
import { getMyTrips } from '../../services/tripService.js';
import './trips.css';

export function AccountTrips({ user, dashboard = false }) {
  const [trips, setTrips] = useState(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    getMyTrips({ signal: controller.signal }).then((data) => {
      if (!controller.signal.aborted) setTrips(data);
    }).catch((err) => {
      if (controller.signal.aborted) return;
      setError(err.status === 401
        ? '로그인 상태를 다시 확인해 주세요.'
        : '여행 목록을 불러오지 못했습니다.');
    });
    return () => controller.abort();
  }, [attempt]);

  function retry() {
    setError('');
    setAttempt((value) => value + 1);
  }

  return (
    <div className="feature-page my-trips">
      <PageHeader
        title={dashboard ? `반가워요, ${user.user_name}님` : '내 여행'}
        description={dashboard ? '참여 중인 여행과 일정을 확인하세요.' : '참여 중인 여행 목록입니다.'}
        action={dashboard && <Button to={PATHS.trips} variant="secondary">내 여행</Button>}
      />
      {dashboard && <h2>참여 중인 여행</h2>}
      {error && <Card><p role="alert">{error}</p><Button onClick={retry}>다시 시도</Button></Card>}
      {!error && !trips && <p role="status">여행을 불러오는 중입니다…</p>}
      {trips?.length === 0 && (
        <EmptyState title="참여 중인 여행이 없습니다" description="참가자로 등록된 여행을 여기에서 볼 수 있습니다." />
      )}
      {trips?.length > 0 && (
        <div className="trip-grid">
          {trips.map(({ trip_id, trip_name, settlement_currency }) => (
            <Card as="article" key={trip_id}>
              <h3>{trip_name}</h3>
              <p>정산 통화 {settlement_currency}</p>
              <Button to={PATHS.schedule(trip_id)} icon={CalendarDays} variant="secondary">일정 보기</Button>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}

export default function MyTripsPage() {
  const { user } = useAuth();
  if (user) return <AccountTrips key={user.user_id} user={user} />;
  return (
    <div className="feature-page my-trips">
      <PageHeader title="데모 여행" description="로컬 시연용 여행입니다." />
      <div className="trip-grid">
        {demoTrips.filter((trip) => trip.id === DEMO_TRIP_ID).map((trip) => (
          <Card as="article" key={trip.id}>
            <h2>{trip.name}</h2>
            <Button to={PATHS.schedule(trip.id)} icon={CalendarDays} variant="secondary">일정 보기</Button>
            <Button to={PATHS.expenses(trip.id)} variant="outline">지출 보기</Button>
          </Card>
        ))}
      </div>
    </div>
  );
}
