import { useEffect, useId, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { useParams } from 'react-router-dom';
import Button from '../../components/ui/Button.jsx';
import Card from '../../components/ui/Card.jsx';
import Input from '../../components/ui/Input.jsx';
import PageHeader from '../../components/ui/PageHeader.jsx';
import Select from '../../components/ui/Select.jsx';
import { useAuth } from '../../contexts/AuthContext.jsx';
import { DEMO_TRIP_ID, PATHS } from '../../routes/paths.js';
import { deleteSchedule, getScheduleCalendar, getScheduleCategories, saveSchedule } from '../../services/scheduleService.js';
import './schedule.css';

const weekdays = ['일', '월', '화', '수', '목', '금', '토'];
const pad = (value) => String(value).padStart(2, '0');

function localDateKey(date) {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function emptyDraft(day) {
  return { title: '', description: '', location_name: '', category: 'general',
    all_day: false, start_at: `${day}T09:00`, end_at: '' };
}

function asDateInput(value, allDay, hour) {
  if (!value) return '';
  if (allDay) return value.slice(0, 10);
  return value.length === 10 ? `${value}T${hour}:00` : value;
}

function scheduleError(error) {
  switch (error.status) {
    case 400:
    case 422: return '일정 제목과 날짜, 시작·종료 시각을 확인해 주세요.';
    case 401: return '로그인 상태를 다시 확인해 주세요.';
    case 403: return '이 여행 일정에 접근할 권한이 없습니다.';
    case 404: return '여행이나 일정을 찾지 못했습니다. 데모라면 로컬 데모 설정을 확인해 주세요.';
    case 409: return '일정 데이터가 변경되었습니다. 목록을 새로 불러온 후 다시 시도해 주세요.';
    default: return '일정 서버에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요.';
  }
}

function ScheduleForm({ draft, categories, update, busy, error, onSave, onCancel }) {
  const memoId = useId();
  const inputType = draft.all_day ? 'date' : 'datetime-local';
  const range = draft.all_day
    ? { min: '1970-01-01', max: '2100-12-31' }
    : { min: '1970-01-01T00:00', max: '2100-12-31T23:59:59' };
  return (
    <Card as="section" className="schedule-edit-panel">
      <h2>{draft.id ? '일정 수정' : '일정 추가'}</h2>
      {error && <p role="alert">{error}</p>}
      <form className="schedule-form" onSubmit={onSave}>
        <fieldset disabled={busy}>
          <Input label="제목" name="title" value={draft.title} onChange={update} required maxLength={100} />
          <Select label="분류" name="category" value={draft.category} onChange={update}
            options={categories.map(({ code, label }) => ({ value: code, label }))} />
          <Input label="장소" name="location_name" value={draft.location_name} onChange={update} maxLength={150} />
          <label className="schedule-form__all-day"><input name="all_day" type="checkbox" checked={draft.all_day} onChange={update} /> 종일 일정</label>
          <div className="schedule-form__dates">
            <Input label="시작" name="start_at" type={inputType} {...range} step={draft.all_day ? undefined : 1}
              value={draft.start_at} onChange={update} required />
            <Input label="종료" name="end_at" type={inputType} {...range} step={draft.all_day ? undefined : 1}
              value={draft.end_at} onChange={update} />
          </div>
          <div className="field">
            <label className="field__label" htmlFor={memoId}>메모</label>
            <textarea id={memoId} name="description" maxLength={2000} rows={3} value={draft.description} onChange={update} />
          </div>
          <div className="schedule-actions">
            <Button type="submit">{busy ? '저장 중…' : '저장'}</Button>
            <Button variant="secondary" onClick={onCancel}>취소</Button>
          </div>
        </fieldset>
      </form>
    </Card>
  );
}

function ScheduleCalendar({ monthKey, selectMonth, selectedDay, setDay, days, disabled }) {
  const [year, month] = monthKey.split('-').map(Number);
  const yearMonth = `${year}-${pad(month)}`;
  const firstWeekday = new Date(Date.UTC(year, month - 1, 1)).getUTCDay();
  const dayCount = new Date(Date.UTC(year, month, 0)).getUTCDate();

  function shiftMonth(amount) {
    const next = new Date(Date.UTC(year, month - 1 + amount, 1));
    selectMonth(`${next.getUTCFullYear()}-${pad(next.getUTCMonth() + 1)}`);
  }

  return (
    <Card as="section" className="schedule-calendar">
      <div className="schedule-calendar__month">
        <Button variant="secondary" aria-label="이전 달" disabled={disabled || monthKey === '1970-01'} onClick={() => shiftMonth(-1)}><ChevronLeft size={18} /></Button>
        <h2>{year}년 {month}월</h2>
        <Button variant="secondary" aria-label="다음 달" disabled={disabled || monthKey === '2100-12'} onClick={() => shiftMonth(1)}><ChevronRight size={18} /></Button>
      </div>
      <div className="schedule-calendar__days">
        {weekdays.map((weekday) => <span key={weekday} className="schedule-calendar__weekday">{weekday}</span>)}
        {Array.from({ length: firstWeekday }, (_, i) => <span key={`blank-${i}`} aria-hidden="true" />)}
        {Array.from({ length: dayCount }, (_, i) => {
          const date = `${yearMonth}-${pad(i + 1)}`;
          const count = days[date]?.length ?? 0;
          return (
            <button key={date} type="button" className="schedule-calendar__day"
              aria-label={`${date} 일정 ${count}개`} aria-pressed={date === selectedDay} disabled={disabled} onClick={() => setDay(date)}>
              {i + 1}
              {count > 0 && <small aria-hidden="true">{count}</small>}
            </button>
          );
        })}
      </div>
    </Card>
  );
}

function TripSchedule({ tripId }) {
  const today = localDateKey(new Date());
  const [selectedDay, setSelectedDay] = useState(today);
  const [monthKey, setMonthKey] = useState(today.slice(0, 7));
  const [data, setData] = useState(null);
  const [loadError, setLoadError] = useState('');
  const [changeError, setChangeError] = useState('');
  const [revision, setRevision] = useState(0);
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState(false);
  const mutation = useRef(false);

  useEffect(() => {
    const [year, month] = monthKey.split('-').map(Number);
    const controller = new AbortController();
    Promise.all([
      getScheduleCalendar(tripId, { year, month, signal: controller.signal }),
      getScheduleCategories({ signal: controller.signal }),
    ]).then(([calendar, categories]) => {
      if (!controller.signal.aborted) setData({ monthKey, revision, calendar, categories });
    }).catch((error) => {
      if (!controller.signal.aborted) setLoadError(scheduleError(error));
    });
    return () => controller.abort();
  }, [tripId, monthKey, revision]);

  const currentData = data?.monthKey === monthKey && data.revision === revision ? data : null;

  function selectMonth(next) {
    setLoadError('');
    setMonthKey(next);
    setSelectedDay(`${next}-01`);
  }

  function reload() {
    setLoadError('');
    setRevision((value) => value + 1);
  }

  function showDraft(schedule) {
    setChangeError('');
    setDraft(schedule ? {
      id: schedule.id,
      title: schedule.title,
      description: schedule.description ?? '',
      location_name: schedule.location_name ?? '',
      category: schedule.category,
      all_day: schedule.all_day,
      start_at: asDateInput(schedule.start_at, schedule.all_day, '09'),
      end_at: asDateInput(schedule.end_at, schedule.all_day, '10'),
    } : emptyDraft(selectedDay));
  }

  function updateDraft({ target }) {
    const { name, value, checked } = target;
    setDraft((previous) => name === 'all_day' ? {
      ...previous, all_day: checked,
      start_at: asDateInput(previous.start_at, checked, '09'),
      end_at: asDateInput(previous.end_at, checked, '10'),
    } : { ...previous, [name]: value });
    setChangeError('');
  }

  async function changeSchedule(operation, afterSuccess) {
    if (mutation.current) return;
    mutation.current = true;
    setBusy(true);
    setChangeError('');
    try {
      await operation();
      afterSuccess?.();
      reload();
    } catch (error) {
      setChangeError(scheduleError(error));
    } finally {
      mutation.current = false;
      setBusy(false);
    }
  }

  function submit(event) {
    event.preventDefault();
    const { id, ...values } = draft;
    const withSeconds = (value) => value.length === 16 ? `${value}:00` : value;
    if (!values.title.trim() || (values.end_at && withSeconds(values.end_at) < withSeconds(values.start_at))) {
      setChangeError('일정 제목을 입력하고, 종료를 시작과 같거나 이후로 설정해 주세요.');
      return;
    }
    changeSchedule(() => saveSchedule(tripId, id, {
      ...values,
      title: values.title.trim(),
      end_at: values.end_at || null,
    }), () => {
      setMonthKey(values.start_at.slice(0, 7));
      setSelectedDay(values.start_at.slice(0, 10));
      setDraft(null);
    });
  }

  function remove(schedule) {
    if (window.confirm(`‘${schedule.title}’ 일정을 삭제할까요?`)) {
      changeSchedule(() => deleteSchedule(tripId, schedule.id));
    }
  }

  const daySchedules = currentData?.calendar.days[selectedDay] ?? [];
  const categories = currentData?.categories ?? data?.categories ?? [];

  return (
    <div className="feature-page schedule-page">
      <PageHeader title="일정 관리" description={tripId === DEMO_TRIP_ID ? '제주 데모 여행의 일정을 관리합니다.' : '날짜별로 여행 일정을 확인하고 관리하세요.'}
        action={<Button to={PATHS.trips} variant="secondary">내 여행</Button>} />
      <div className="schedule-page__columns">
        <ScheduleCalendar monthKey={monthKey} selectMonth={selectMonth} selectedDay={selectedDay} setDay={setSelectedDay}
          days={currentData?.calendar.days ?? {}} disabled={busy || Boolean(draft)} />
        <Card as="section" className="schedule-agenda">
          <div className="schedule-agenda__header">
            <h2>{selectedDay} 일정</h2>
            <Button disabled={!currentData || busy || Boolean(draft)} onClick={() => showDraft()}>일정 추가</Button>
          </div>
          {loadError && <div><p role="alert">{loadError}</p><Button variant="secondary" onClick={reload}>다시 시도</Button></div>}
          {!currentData && !loadError && <p role="status">일정을 불러오는 중입니다…</p>}
          {currentData && daySchedules.length === 0 && <p>등록된 일정이 없습니다.</p>}
          {!draft && changeError && <p role="alert">{changeError}</p>}
          {daySchedules.length > 0 && (
            <ul className="schedule-agenda__list">
              {daySchedules.map((schedule) => (
                <li key={schedule.id}>
                  <h3>{schedule.title}</h3>
                  <p>{schedule.all_day ? '종일' : `${schedule.start_at.replace('T', ' ').slice(0, 16)} ~ ${schedule.end_at.replace('T', ' ').slice(0, 16)}`}</p>
                  {schedule.location_name && <p>{schedule.location_name}</p>}
                  {schedule.description && <p className="schedule-agenda__description">{schedule.description}</p>}
                  <div className="schedule-actions">
                    <Button size="sm" variant="secondary" disabled={busy || Boolean(draft)} onClick={() => showDraft(schedule)}>수정</Button>
                    <Button size="sm" variant="secondary" disabled={busy || Boolean(draft)} onClick={() => remove(schedule)}>삭제</Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
      {draft && <ScheduleForm draft={draft} categories={categories} update={updateDraft} busy={busy} error={changeError}
        onSave={submit} onCancel={() => { setDraft(null); setChangeError(''); }} />}
    </div>
  );
}

export default function SchedulePage() {
  const { tripId } = useParams();
  const { user } = useAuth();
  const permitted = user ? /^[1-9][0-9]*$/.test(tripId) : tripId === DEMO_TRIP_ID;
  if (!permitted) {
    return <PageHeader title="이 여행 일정을 열 수 없습니다" action={<Button to={PATHS.trips}>내 여행으로</Button>} />;
  }
  return <TripSchedule key={`${user?.user_id ?? 'demo'}:${tripId}`} tripId={tripId} />;
}
