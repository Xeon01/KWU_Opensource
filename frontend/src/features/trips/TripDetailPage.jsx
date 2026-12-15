import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  ArrowLeft,
  ArrowLeftRight,
  CalendarDays,
  ChartNoAxesColumn,
  MapPin,
  Receipt,
  UserPlus,
  UsersRound,
} from 'lucide-react';
import Button from '../../components/ui/Button.jsx';
import Card from '../../components/ui/Card.jsx';
import Input from '../../components/ui/Input.jsx';
import PageHeader from '../../components/ui/PageHeader.jsx';
import { useAuth } from '../../contexts/AuthContext.jsx';
import { DEMO_TRIP_ID, PATHS } from '../../routes/paths.js';
import {
  getExpenses,
  getSettlement,
  getTripParticipants,
  inviteTripParticipant,
} from '../../services/expenseService.js';
import { getTripSchedules } from '../../services/scheduleService.js';
import '../expenses/expenses.css';
import './tripDetail.css';

function formatMoney(value, currency = 'KRW') {
  try {
    return new Intl.NumberFormat('ko-KR', {
      style: 'currency',
      currency,
      maximumFractionDigits: 2,
    }).format(Number(value) || 0);
  } catch {
    return `${Number(value) || 0} ${currency}`;
  }
}

function inviteErrorText(err) {
  switch (err?.status) {
    case 400:
      return '올바른 이메일 주소를 입력해 주세요.';
    case 401:
      return '로그인 상태를 다시 확인해 주세요.';
    case 403:
      return '참가자를 초대할 권한이 없습니다.';
    case 404:
      return '해당 이메일로 가입된 사용자를 찾을 수 없습니다.';
    case 409:
      return '이미 이 여행에 참여 중인 사용자입니다.';
    default:
      return '참가자를 추가하지 못했습니다. 잠시 후 다시 시도해 주세요.';
  }
}

function loadErrorText(err) {
  switch (err?.status) {
    case 401:
      return '로그인 상태를 다시 확인해 주세요.';
    case 403:
      return '이 여행에 접근할 권한이 없습니다.';
    case 404:
      return '여행을 찾지 못했습니다.';
    default:
      return '여행 상세 정보를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.';
  }
}

function TripDetailContent({ tripId }) {
  const [info, setInfo] = useState(null);
  const [schedules, setSchedules] = useState([]);
  const [expenses, setExpenses] = useState([]);
  const [settlement, setSettlement] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);

  const [inviteEmail, setInviteEmail] = useState('');
  const [inviting, setInviting] = useState(false);
  const [inviteError, setInviteError] = useState('');
  const [inviteNotice, setInviteNotice] = useState('');

  const loadAll = useCallback(async (signal) => {
    const [partRes, schedRes, expRes, setRes] = await Promise.all([
      getTripParticipants(tripId, { signal }),
      getTripSchedules(tripId, { signal }),
      getExpenses(tripId, { signal }),
      getSettlement(tripId, { signal }),
    ]);
    if (signal?.aborted) return;
    setInfo(partRes);
    setSchedules(schedRes);
    setExpenses(expRes.expenses || []);
    setSettlement(setRes);
  }, [tripId]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError('');
    loadAll(controller.signal)
      .catch((err) => {
        if (!controller.signal.aborted) setError(loadErrorText(err));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [loadAll, attempt]);

  async function handleInvite(event) {
    event.preventDefault();
    const cleaned = inviteEmail.trim();
    setInviteError('');
    setInviteNotice('');
    if (!cleaned) {
      setInviteError('초대할 팀원의 이메일을 입력해 주세요.');
      return;
    }
    setInviting(true);
    try {
      const res = await inviteTripParticipant(tripId, cleaned);
      const added = res.participant;
      setInfo((prev) => prev
        ? { ...prev, participants: [...(prev.participants || []), added] }
        : prev);
      setInviteEmail('');
      setInviteNotice(`${added.user_name}님이 여행 참가자로 추가되었습니다.`);
    } catch (err) {
      setInviteError(inviteErrorText(err));
    } finally {
      setInviting(false);
    }
  }

  const participants = info?.participants || [];
  const currency = info?.settlement_currency || 'KRW';
  const modules = [
    { title: '일정 관리', desc: '캘린더 · 위치 핀 등록', icon: CalendarDays, to: PATHS.schedule(tripId) },
    { title: '장소 / 지도', desc: '전 세계 검색 · 날씨 · 환율', icon: MapPin, to: PATHS.places(tripId) },
    { title: '지출 내역', desc: '외화 환율 · 공동 지출', icon: Receipt, to: PATHS.expenses(tripId) },
    { title: '자동 정산', desc: '최소 송금 경로 계산', icon: ArrowLeftRight, to: PATHS.settlement(tripId) },
    { title: '여행 통계', desc: '인원 · 항목 · 일자별 분석', icon: ChartNoAxesColumn, to: PATHS.statistics(tripId) },
  ];

  return (
    <div className="feature-page trip-detail">
      <Link to={PATHS.trips} className="feature-page__back"><ArrowLeft size={16} /> 내 여행으로 돌아가기</Link>
      <PageHeader
        eyebrow="TRIP OVERVIEW"
        title={info?.trip_name || '여행 상세'}
        description={`정산 통화: ${currency} · 일정·장소·지출·정산·통계를 한눈에 확인하세요.`}
      />

      {error && (
        <Card>
          <p role="alert">{error}</p>
          <Button variant="secondary" onClick={() => setAttempt((v) => v + 1)}>다시 시도</Button>
        </Card>
      )}

      {!error && loading && !info && <p role="status">여행 정보를 불러오는 중입니다…</p>}

      {!error && info && (
        <>
          <section className="trip-detail__stats" aria-label="여행 요약">
            <Card className="trip-detail__stat">
              <span>참가자</span>
              <strong>{participants.length}명</strong>
            </Card>
            <Card className="trip-detail__stat">
              <span>등록된 일정</span>
              <strong>{schedules.length}건</strong>
            </Card>
            <Card className="trip-detail__stat">
              <span>등록된 지출</span>
              <strong>{expenses.length}건</strong>
            </Card>
            <Card className="trip-detail__stat">
              <span>총 지출 금액</span>
              <strong>{formatMoney(settlement?.total_amount ?? 0, currency)}</strong>
            </Card>
          </section>

          <section className="trip-detail__modules" aria-label="여행 기능 바로가기">
            {modules.map(({ title, desc, icon: Icon, to }) => (
              <Link className="trip-detail__module" to={to} key={title}>
                <span className="trip-detail__module-icon"><Icon size={18} aria-hidden="true" /></span>
                <strong>{title}</strong>
                <small>{desc}</small>
              </Link>
            ))}
          </section>

          <Card as="section" className="expense-participants-card">
            <div className="expense-participants-card__head">
              <h2><UsersRound size={18} style={{ verticalAlign: 'text-bottom', marginRight: 6 }} />참가자 관리 ({participants.length}명)</h2>
              <span>{info.is_demo ? '데모 여행 참가자 (user1, user2)' : '이메일로 함께 여행할 사용자를 초대할 수 있습니다.'}</span>
            </div>
            <div className="expense-participant-chips">
              {participants.map((member) => (
                <span className="expense-participant-chip" key={member.key}>
                  <strong>{member.user_name}</strong>
                  {member.user_email && <small>{member.user_email}</small>}
                </span>
              ))}
            </div>
            {!info.is_demo && (
              <form className="expense-invite-form" onSubmit={handleInvite}>
                <Input
                  label="이메일로 참가자 초대"
                  name="invite_email"
                  type="email"
                  value={inviteEmail}
                  onChange={(e) => { setInviteEmail(e.target.value); setInviteError(''); }}
                  placeholder="friend@example.com"
                  disabled={inviting}
                />
                <Button type="submit" variant="secondary" icon={UserPlus} disabled={inviting}>
                  {inviting ? '추가 중…' : '참가자 추가'}
                </Button>
              </form>
            )}
            {inviteError && <p className="expense-message expense-message--error" role="alert">{inviteError}</p>}
            {inviteNotice && <p className="expense-message" role="status">{inviteNotice}</p>}
          </Card>

          <div className="trip-detail__grid">
            <Card as="section" className="trip-detail__panel">
              <div className="trip-detail__panel-head">
                <h2>일정 미리보기</h2>
                <Button size="sm" variant="secondary" to={PATHS.schedule(tripId)}>전체 일정</Button>
              </div>
              {schedules.length === 0 ? (
                <p className="trip-detail__empty">아직 등록된 일정이 없습니다.</p>
              ) : (
                <ul className="trip-detail__list">
                  {schedules.slice(0, 5).map((item) => (
                    <li key={item.id}>
                      <div>
                        <strong>{item.title}</strong>
                        <small>
                          {item.all_day ? item.start_at.slice(0, 10) : item.start_at.replace('T', ' ').slice(0, 16)}
                          {item.location_name ? ` · ${item.location_name}` : ''}
                        </small>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card as="section" className="trip-detail__panel">
              <div className="trip-detail__panel-head">
                <h2>최근 지출</h2>
                <Button size="sm" variant="secondary" to={PATHS.expenses(tripId)}>지출 관리</Button>
              </div>
              {expenses.length === 0 ? (
                <p className="trip-detail__empty">아직 등록된 지출이 없습니다.</p>
              ) : (
                <ul className="trip-detail__list">
                  {expenses.slice(0, 5).map((item) => (
                    <li key={item.id}>
                      <div>
                        <strong>{item.description}</strong>
                        <small>{item.paid_by} 결제 · {String(item.paid_at).slice(0, 10)}</small>
                      </div>
                      <strong>{formatMoney(item.amount, currency)}</strong>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>
        </>
      )}
    </div>
  );
}

export default function TripDetailPage() {
  const { tripId } = useParams();
  const { user } = useAuth();
  const permitted = user ? /^[1-9][0-9]*$/.test(tripId) : tripId === DEMO_TRIP_ID;
  if (!permitted) {
    return <PageHeader title="이 여행을 열 수 없습니다" action={<Button to={PATHS.trips}>내 여행으로</Button>} />;
  }
  return <TripDetailContent key={`${user?.user_id ?? 'demo'}:${tripId}`} tripId={tripId} />;
}
