import { useEffect, useRef, useState } from 'react';
import { ArrowLeftRight, CalendarDays, ChartNoAxesColumn, MapPin, MapPinned, Plus, Receipt, UsersRound, Trash2, RefreshCw } from 'lucide-react';
import TripRouteMap from '../../components/map/TripRouteMap.jsx';
import Button from '../../components/ui/Button.jsx';
import Card from '../../components/ui/Card.jsx';
import EmptyState from '../../components/ui/EmptyState.jsx';
import Input from '../../components/ui/Input.jsx';
import PageHeader from '../../components/ui/PageHeader.jsx';
import Select from '../../components/ui/Select.jsx';
import { useAuth } from '../../contexts/AuthContext.jsx';
import { PATHS } from '../../routes/paths.js';
import { getCurrencies } from '../../services/currencyService.js';
import { getTripSchedules } from '../../services/scheduleService.js';
import { createTrip, getMyTrips, deleteTrip, getInvitations, respondInvitation } from '../../services/tripService.js';
import { SETTLEMENT_CURRENCY, canSubmitCurrency, currencySelectOptions } from '../../utils/currencyOptions.js';
import './trips.css';

function tripCreateError(err) {
  switch (err?.status) {
    case 400:
    case 422:
      return '여행 이름과 정산 통화를 확인해 주세요.';
    case 401:
      return '로그인 상태를 다시 확인해 주세요.';
    case 403:
      return '요청이 허용되지 않았습니다. http://localhost:5173 주소에서 접속했는지 확인해 주세요.';
    default:
      return '여행을 생성하지 못했습니다. 잠시 후 다시 시도해 주세요.';
  }
}

function scheduleLoadError(err) {
  switch (err?.status) {
    case 401:
      return '로그인 상태를 다시 확인해 주세요.';
    case 403:
      return '이 여행 일정 지도에 접근할 권한이 없습니다.';
    case 404:
      return '여행 정보를 찾지 못했습니다.';
    default:
      return '여행 일정을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.';
  }
}

function formatStopTime(schedule) {
  const start = String(schedule.start_at ?? '').replace('T', ' ');
  if (!start) return '';
  return schedule.all_day ? `${start.slice(0, 10)} (종일)` : start.slice(0, 16);
}

function TripMapSection({ tripId, tripName }) {
  const [schedules, setSchedules] = useState(null);
  const [error, setError] = useState('');
  const [selectedScheduleId, setSelectedScheduleId] = useState(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setSchedules(null);
    setError('');
    setSelectedScheduleId(null);
    getTripSchedules(tripId, { signal: controller.signal })
      .then((list) => {
        if (!controller.signal.aborted) {
          setSchedules(list);
        }
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          setError(scheduleLoadError(err));
        }
      });
    return () => controller.abort();
  }, [tripId, attempt]);

  const pinned = (schedules ?? []).filter(
    (item) => Number.isFinite(item.latitude) && Number.isFinite(item.longitude),
  );
  const unpinnedCount = (schedules ?? []).length - pinned.length;

  return (
    <Card as="section" className="trip-map-section">
      <div className="trip-map-section__header">
        <div>
          <h2>{tripName} 지도 · 날씨</h2>
          <p>
            핀에 마우스를 올리거나 클릭하면 위치 이름과 날씨를 확인할 수 있습니다.
            {schedules !== null && ` (지도 핀 ${pinned.length}개)`}
          </p>
        </div>
        <Button to={PATHS.schedule(tripId)} icon={CalendarDays} variant="secondary">
          일정 관리 / 위치 추가
        </Button>
      </div>

      {error && (
        <div className="trip-map-section__error">
          <p role="alert">{error}</p>
          <Button variant="secondary" onClick={() => setAttempt((v) => v + 1)}>다시 시도</Button>
        </div>
      )}

      {!error && schedules === null && <p role="status">여행 지도와 일정을 불러오는 중입니다…</p>}

      {!error && schedules !== null && (
        <div className="trip-map-section__layout">
          <TripRouteMap
            schedules={schedules}
            tripName={tripName}
            selectedScheduleId={selectedScheduleId}
            onSelectSchedule={setSelectedScheduleId}
          />
          <div className="trip-map-stops">
            <h3>계획된 위치 ({pinned.length})</h3>
            {pinned.length === 0 ? (
              <p className="trip-map-stops__empty">
                좌표가 등록된 일정이 없습니다.{' '}
                {unpinnedCount > 0
                  ? `위치 미지정 일정 ${unpinnedCount}개에 좌표를 추가해 보세요.`
                  : '일정 관리에서 장소를 검색하거나 지도를 클릭해 위치를 추가해 보세요.'}
              </p>
            ) : (
              <ol className="trip-map-stops__list">
                {pinned.map((item, index) => (
                  <li key={item.id}>
                    <button
                      type="button"
                      className={`trip-map-stop${selectedScheduleId === item.id ? ' trip-map-stop--active' : ''}`}
                      onClick={() => setSelectedScheduleId(item.id)}
                    >
                      <span className="trip-map-stop__num">{index + 1}</span>
                      <span className="trip-map-stop__body">
                        <strong>{item.location_name || item.title}</strong>
                        {item.location_name && item.title !== item.location_name && (
                          <small>{item.title}</small>
                        )}
                        <small>{formatStopTime(item)}</small>
                      </span>
                    </button>
                  </li>
                ))}
              </ol>
            )}
            {pinned.length > 0 && unpinnedCount > 0 && (
              <p className="trip-map-stops__hint">
                <MapPin size={14} aria-hidden="true" /> 위치 좌표가 없는 일정 {unpinnedCount}개는 지도에 표시되지 않습니다.
              </p>
            )}
          </div>
        </div>
      )}
    </Card>
  );
}

export function AccountTrips({ user }) {
  const [trips, setTrips] = useState(null);
  const [invitations, setInvitations] = useState([]);
  const [inviteError, setInviteError] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [selectedTripId, setSelectedTripId] = useState(null);

  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState({ trip_name: '', settlement_currency: SETTLEMENT_CURRENCY });
  const [saving, setSaving] = useState(false);
  const savingRef = useRef(false);
  const [formError, setFormError] = useState('');
  const [notice, setNotice] = useState('');
  const [currencyStatus, setCurrencyStatus] = useState('idle');
  const [currencies, setCurrencies] = useState([]);
  const [currencyAttempt, setCurrencyAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    getMyTrips({ signal: controller.signal }).then((data) => {
      if (!controller.signal.aborted) {
        setTrips(data);
        setSelectedTripId((current) => {
          if (current != null && data.some((t) => t.trip_id === current)) return current;
          return data[0]?.trip_id ?? null;
        });
      }
    }).catch((err) => {
      if (controller.signal.aborted) return;
      setError(err.status === 401
        ? '로그인 상태를 다시 확인해 주세요.'
        : '여행 목록을 불러오지 못했습니다.');
    });
    setInviteError('');
    getInvitations({signal: controller.signal}).then(data => {
      if (!controller.signal.aborted) setInvitations(data.invitations || []);
    }).catch(() => { if (!controller.signal.aborted) setInviteError('받은 초대를 불러오지 못했습니다.'); });
    return () => controller.abort();
  }, [attempt]);

  useEffect(() => {
    if (!creating) return;
    const controller = new AbortController();
    let active = true;
    const timer = setTimeout(() => controller.abort(), 15000);
    setCurrencyStatus('loading');
    getCurrencies({ signal: controller.signal })
      .then((list) => {
        if (!active) return;
        setCurrencies(list);
        setCurrencyStatus('ready');
      })
      .catch(() => {
        if (active) setCurrencyStatus('error');
      })
      .finally(() => clearTimeout(timer));
    return () => { active = false; clearTimeout(timer); controller.abort(); };
  }, [creating, currencyAttempt]);

  function retry() {
    setError('');
    setAttempt((value) => value + 1);
  }

  function openCreate() {
    setCreating(true);
    setFormError('');
    setNotice('');
  }

  function cancelCreate() {
    setCreating(false);
    setFormError('');
  }

  function updateField(event) {
    const { name, value } = event.target;
    setForm((current) => ({ ...current, [name]: value }));
    setFormError('');
  }

  const currencyAllowed = canSubmitCurrency(form.settlement_currency, currencyStatus, currencies);
  const currencyOptions = currencySelectOptions(currencyStatus, currencies, form.settlement_currency);

  async function handleCreate(event) {
    event.preventDefault();
    if (savingRef.current) return;
    setFormError('');
    setNotice('');
    const tripName = form.trip_name.trim();
    if (!tripName) {
      setFormError('여행 이름을 입력해 주세요.');
      return;
    }
    if (!currencyAllowed) {
      setFormError('지원 여부가 확인된 정산 통화를 선택해 주세요.');
      return;
    }
    savingRef.current = true;
    setSaving(true);
    try {
      const created = await createTrip({
        trip_name: tripName,
        settlement_currency: form.settlement_currency,
      });
      setTrips((previous) => [created, ...(previous ?? [])]);
      setSelectedTripId(created.trip_id);
      setForm({ trip_name: '', settlement_currency: SETTLEMENT_CURRENCY });
      setCreating(false);
      setNotice('새 여행이 생성되었습니다.');
    } catch (err) {
      setFormError(tripCreateError(err));
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  async function handleReply(id, accept) {
    if (busy) return;
    setBusy(true); setInviteError('');
    try {
      await respondInvitation(id, accept);
      setInvitations(current => current.filter(i => i.trip_id !== id));
      setNotice(accept ? '초대를 수락했습니다. 여행 목록에 추가됩니다.' : '초대를 거절했습니다.');
      retry();
    } catch { setInviteError('초대를 처리하지 못했습니다. 목록을 새로고침해 주세요.'); }
    finally { setBusy(false); }
  }

  async function handleDelete(id, name) {
    if (busy || !window.confirm(`${name} 여행을 삭제할까요? 모든 참가자의 일정, 지출 및 정산 정보도 삭제됩니다.`)) return;
    setBusy(true); setError('');
    try {
      await deleteTrip(id);
      setTrips(current => current.filter(t => t.trip_id !== id));
      setNotice('여행이 삭제되었습니다.');
      retry();
    } catch { setError('여행을 삭제하지 못했습니다. 호스트 권한을 확인해 주세요.'); }
    finally { setBusy(false); }
  }

  const selectedTrip = trips?.find((t) => t.trip_id === selectedTripId) ?? trips?.[0] ?? null;

  return (
    <div className="feature-page my-trips">
      <PageHeader
        title="내 여행"
        description="참여 중인 여행 목록과 계획 지도입니다."
        action={
          <div className="my-trips__actions">
            <Button icon={Plus} onClick={openCreate} disabled={creating}>새 여행 만들기</Button>
            <Button icon={RefreshCw} variant="secondary" disabled={busy} onClick={retry}>새로고침</Button>
          </div>
        }
      />

      {creating && (
        <Card as="section" className="trip-create-panel">
          <h2>새 여행 만들기</h2>
          <form className="trip-create-form" onSubmit={handleCreate}>
            <fieldset disabled={saving}>
              <Input
                label="여행 이름"
                name="trip_name"
                value={form.trip_name}
                onChange={updateField}
                placeholder="예: 도쿄 3박 4일"
                maxLength={100}
                required
              />
              <Select
                label="정산 통화"
                name="settlement_currency"
                value={form.settlement_currency}
                onChange={updateField}
                options={currencyOptions}
                helper="기본 정산 통화: KRW"
                required
              />
              {currencyStatus === 'loading' && (
                <p className="trip-create-form__status" role="status">지원 통화 목록 조회 중… (KRW는 선택 가능)</p>
              )}
              {currencyStatus === 'error' && (
                <p className="trip-create-form__status" role="alert">
                  외화 목록을 불러오지 못했습니다. KRW로 여행을 만들 수 있습니다.{' '}
                  <button
                    type="button"
                    className="trip-create-form__retry"
                    onClick={() => setCurrencyAttempt((value) => value + 1)}
                    disabled={saving}
                  >
                    다시 조회
                  </button>
                </p>
              )}
              {formError && <p role="alert">{formError}</p>}
              <div className="trip-create-form__actions">
                <Button type="submit" disabled={saving || !currencyAllowed}>
                  {saving ? '생성 중…' : '여행 만들기'}
                </Button>
                <Button variant="secondary" onClick={cancelCreate}>취소</Button>
              </div>
            </fieldset>
          </form>
        </Card>
      )}

      {notice && <p role="status">{notice}</p>}
      <Card as="section" className="trip-invitations">
        <h2>받은 여행 초대 ({invitations.length})</h2>
        {inviteError && <p role="alert">{inviteError}</p>}
        {!inviteError && !invitations.length && <p>받은 초대가 없습니다.</p>}
        {invitations.map(i => <div className="trip-invite-row" key={i.trip_id}>
          <div><strong>{i.trip_name}</strong><p>{i.host_name}님의 초대 · {i.settlement_currency}</p></div>
          <div className="my-trips__card-actions"><Button disabled={busy} onClick={() => handleReply(i.trip_id,true)}>수락</Button><Button variant="secondary" disabled={busy} onClick={() => handleReply(i.trip_id,false)}>거절</Button></div>
        </div>)}
      </Card>
      {error && <Card><p role="alert">{error}</p><Button onClick={retry}>다시 시도</Button></Card>}
      {!error && !trips && <p role="status">여행을 불러오는 중입니다…</p>}
      <div className="my-trips__split">
        <section className="my-trips__list" aria-label="여행 목록">
          <h2>여행 목록</h2>
          {trips?.length === 0 && <EmptyState title="참여 중인 여행이 없습니다" description="여행을 만들거나 받은 초대를 수락해 주세요." />}
          <div className="trip-grid">
            {(trips || []).map(({ trip_id, trip_name, settlement_currency, owner_id }) => {
              const active = selectedTrip?.trip_id === trip_id;
              return (
                <Card as="article" key={trip_id} className={active ? 'trip-item--selected' : ''}>
                  <h3>{trip_name}</h3>
                  <p>정산 통화 {settlement_currency} · {owner_id === user.user_id ? "호스트" : "참가자"}</p>
                  <div className="my-trips__card-actions">
                    <Button
                      variant={active ? 'primary' : 'outline'}
                      icon={MapPin}
                      onClick={() => setSelectedTripId(trip_id)}
                    >
                      {active ? '지도 표시 중' : '지도에서 보기'}
                    </Button>
                    <Button to={PATHS.trip(trip_id)} icon={UsersRound} variant="secondary">상세</Button>
                    <Button to={PATHS.schedule(trip_id)} icon={CalendarDays} variant="secondary">일정</Button>
                    <Button to={PATHS.places(trip_id)} icon={MapPinned} variant="secondary">장소·날씨</Button>
                    <Button to={PATHS.expenses(trip_id)} icon={Receipt} variant="secondary">지출</Button>
                    <Button to={PATHS.settlement(trip_id)} icon={ArrowLeftRight} variant="secondary">정산</Button>
                    <Button to={PATHS.statistics(trip_id)} icon={ChartNoAxesColumn} variant="secondary">통계</Button>
                    {owner_id === user.user_id && <Button icon={Trash2} variant="outline" disabled={busy} onClick={() => handleDelete(trip_id,trip_name)}>여행 삭제</Button>}
                  </div>
                </Card>
              );
            })}
          </div>
        </section>
        <section className="my-trips__map" aria-label="선택한 여행 지도">
          {selectedTrip ? <TripMapSection key={selectedTrip.trip_id} tripId={selectedTrip.trip_id} tripName={selectedTrip.trip_name} /> :
            <Card as="section" className="trip-map-section"><h2>여행 지도</h2><p>여행을 선택하면 일정 위치가 표시됩니다.</p><TripRouteMap schedules={[]} tripName="여행 지도" /></Card>}
        </section>
      </div>
    </div>
  );
}

export default function MyTripsPage() {
  const { user } = useAuth();
  return user ? <AccountTrips key={user.user_id} user={user} /> : null;
}
