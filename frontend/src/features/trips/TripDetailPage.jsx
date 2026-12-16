import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  ArrowLeft,
  ArrowLeftRight,
  CalendarDays,
  ChartNoAxesColumn,
  MapPin,
  Receipt,
  UserPlus, UserMinus, RefreshCw, Clock3,
  UsersRound,
} from 'lucide-react';
import Button from '../../components/ui/Button.jsx';
import Card from '../../components/ui/Card.jsx';
import Input from '../../components/ui/Input.jsx';
import PageHeader from '../../components/ui/PageHeader.jsx';
import { useAuth } from '../../contexts/AuthContext.jsx';
import { PATHS } from '../../routes/paths.js';
import {
  getExpenses,
  getSettlement,
  getTripParticipants,
  inviteTripParticipant,
} from '../../services/expenseService.js';
import { kickParticipant } from '../../services/tripService.js';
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
      return '이미 참여 중이거나 초대가 발송된 사용자입니다.';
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
  const { user } = useAuth();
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
      await inviteTripParticipant(tripId, cleaned);
      setInviteEmail('');
      setInviteNotice('초대를 보냈습니다. 상대방이 수락하면 참가자로 추가됩니다.');
      setAttempt(v => v + 1);
    } catch (err) {
      setInviteError(inviteErrorText(err));
    } finally {
      setInviting(false);
    }
  }

  async function handleKick(member) {
    if (inviting || !window.confirm(`${member.user_name}님을 추방할까요? 기존 지출 및 일정 기록은 유지됩니다.`)) return;
    setInviting(true); setInviteError(''); setInviteNotice('');
    try {
      await kickParticipant(tripId, member.user_id);
      setInviteNotice('참가자를 추방했습니다.');
      setAttempt(v => v + 1);
    } catch { setInviteError('참가자를 추방하지 못했습니다. 호스트 권한을 확인해 주세요.'); }
    finally { setInviting(false); }
  }

  const participants = info?.participants || [];
  const isHost = info?.owner_id === user?.user_id;
  const pendingInvitations = info?.pending_invitations || [];

  // Reconcile changes made by invitees in another tab when returning to this screen.
  useEffect(() => {
    if (!isHost) return;
    const refresh = () => setAttempt(v => v + 1);
    window.addEventListener('focus', refresh);
    return () => window.removeEventListener('focus', refresh);
  }, [isHost]);
  const myExpenses = expenses.filter(item => Number(item.paid_by_id) === Number(user?.user_id));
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
              <span>{isHost ? '이메일로 초대하고 상대방의 수락을 기다려 주세요.' : '참가자 초대·추방은 호스트만 가능합니다.'}</span>
            </div>
            <div className="expense-participant-chips">
              {participants.map((member) => (
                <span className="expense-participant-chip" key={member.key}>
                  <strong>{member.user_name}{member.user_id === info.owner_id ? " (호스트)" : ""}</strong>
                  {isHost && member.user_id !== info.owner_id && <Button icon={UserMinus} size="sm" variant="outline" disabled={inviting} onClick={() => handleKick(member)}>추방</Button>}
                  {member.user_email && <small>{member.user_email}</small>}
                </span>
              ))}
            </div>
            {isHost && (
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
                  {inviting ? '처리 중…' : '초대 보내기'}
                </Button>
              </form>
            )}
            {isHost && (
              <section className="pending-invites" aria-label="보낸 여행 초대">
                <div className="pending-invites__head">
                  <h3>보낸 초대 ({pendingInvitations.length}명)</h3>
                  <Button size="sm" variant="secondary" icon={RefreshCw} disabled={loading || inviting} onClick={() => setAttempt(v => v + 1)}>새로고침</Button>
                </div>
                {pendingInvitations.length > 0 ? (
                  <ul className="pending-invites__list">
                    {pendingInvitations.map(member => (
                      <li key={member.user_id}>
                        <div><strong>{member.user_name}</strong><small>{member.user_email}</small></div>
                        <span className="pending-invites__status"><Clock3 size={14} aria-hidden="true" /> 수락 대기 중</span>
                      </li>
                    ))}
                  </ul>
                ) : <p className="trip-detail__empty">수락 대기 중인 초대가 없습니다.</p>}
              </section>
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

            <div className="trip-detail__expense-stack">
            <Card as="section" className="trip-detail__panel">
              <div className="trip-detail__panel-head">
                <h2>나의 지출</h2>
                <Button size="sm" variant="secondary" to={PATHS.expenses(tripId)}>지출 관리</Button>
              </div>
              {myExpenses.length === 0 ? (
                <p className="trip-detail__empty">내가 결제한 지출이 없습니다.</p>
              ) : (
                <ul className="trip-detail__list">
                  {myExpenses.map((item) => (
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
            <Card as="section" className="trip-detail__panel">
              <div className="trip-detail__panel-head">
                <h2>전체 지출</h2>
                <Button size="sm" variant="secondary" to={PATHS.expenses(tripId)}>지출 관리</Button>
              </div>
              {expenses.length === 0 ? (
                <p className="trip-detail__empty">아직 등록된 지출이 없습니다.</p>
              ) : (
                <ul className="trip-detail__list">
                  {expenses.map((item) => (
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
          </div>
        </>
      )}
    </div>
  );
}

export default function TripDetailPage() {
  const { tripId } = useParams();
  const { user } = useAuth();
  const permitted = user && /^[1-9][0-9]*$/.test(tripId);
  if (!permitted) {
    return <PageHeader title="이 여행을 열 수 없습니다" action={<Button to={PATHS.trips}>내 여행으로</Button>} />;
  }
  return <TripDetailContent key={`${user?.user_id}:${tripId}`} tripId={tripId} />;
}
