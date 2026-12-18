import { useCallback, useEffect, useRef, useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import { ArrowLeft, ArrowLeftRight, Pencil, Plus, Receipt, RefreshCw, Trash2, UserPlus, UsersRound } from 'lucide-react';
import PageHeader from '../../components/ui/PageHeader.jsx';
import Button from '../../components/ui/Button.jsx';
import Card from '../../components/ui/Card.jsx';
import Input from '../../components/ui/Input.jsx';
import Select from '../../components/ui/Select.jsx';
import { useAuth } from '../../contexts/AuthContext.jsx';
import { PATHS } from '../../routes/paths.js';
import {
  addExpense,
  deleteExpense,
  getExpenses,
  getTripParticipants,
  inviteTripParticipant,
  updateExpense,
} from '../../services/expenseService.js';
import { getCurrencies } from '../../services/currencyService.js';
import { SETTLEMENT_CURRENCY, canSubmitCurrency, currencySelectOptions } from '../../utils/currencyOptions.js';
import { EXPENSE_CATEGORIES, expenseCategoryLabel } from '../../utils/expenseCategories.js';
import './expenses.css';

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

function expenseApiError(err, fallback) {
  switch (err?.status) {
    case 400:
    case 422:
      return '입력한 지출 카테고리, 금액, 통화, 결제일 또는 참가자를 확인해 주세요.';
    case 401:
      return '로그인 상태를 다시 확인해 주세요.';
    case 403:
      return '이 여행 지출에 접근할 권한이 없습니다.';
    case 404:
      return '여행이나 지출 내역을 찾지 못했습니다.';
    case 503:
      return '환율 또는 데이터베이스 서버에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.';
    default:
      return fallback;
  }
}

function TripExpensesContent({ tripId }) {
  const { user } = useAuth();
  const [tripMeta, setTripMeta] = useState({ tripName: '', settlementCurrency: SETTLEMENT_CURRENCY, ownerId: null });
  const [participants, setParticipants] = useState([]);
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const savingRef = useRef(false);
  const [editingId, setEditingId] = useState(null);
  const [deletingId, setDeletingId] = useState(null);
  const formPanelRef = useRef(null);

  const [inviteEmail, setInviteEmail] = useState('');
  const [inviting, setInviting] = useState(false);
  const [inviteError, setInviteError] = useState('');
  const [inviteNotice, setInviteNotice] = useState('');

  const [currencyStatus, setCurrencyStatus] = useState('loading');
  const [currencies, setCurrencies] = useState([]);
  const [currencyAttempt, setCurrencyAttempt] = useState(0);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const [form, setForm] = useState({
    description: '',
    category: '',
    original_amount: '',
    expense_currency: SETTLEMENT_CURRENCY,
    paid_at: new Date().toISOString().slice(0, 10),
    paid_by: '',
  });
  const [selectedParticipants, setSelectedParticipants] = useState([]);

  const loadData = useCallback(async (signal) => {
    const [partRes, expRes] = await Promise.all([
      getTripParticipants(tripId, { signal }),
      getExpenses(tripId, { signal }),
    ]);
    const memberList = partRes.participants || [];
    const settlementCurrency = partRes.settlement_currency || expRes.settlement_currency || SETTLEMENT_CURRENCY;
    setTripMeta({
      tripName: partRes.trip_name || expRes.trip_name || tripId,
      settlementCurrency,
      ownerId: partRes.owner_id,
    });
    setParticipants(memberList);
    setItems(expRes.expenses || []);
    setForm((current) => ({
      ...current,
      expense_currency: current.expense_currency || settlementCurrency,
      paid_by: memberList.some((m) => m.key === current.paid_by)
        ? current.paid_by
        : (memberList[0]?.key || ''),
    }));
    setSelectedParticipants((current) => {
      const valid = current.filter((key) => memberList.some((m) => m.key === key));
      return valid.length > 0 ? valid : memberList.map((m) => m.key);
    });
  }, [tripId]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError('');
    loadData(controller.signal)
      .catch((err) => {
        if (!controller.signal.aborted) {
          setError(expenseApiError(err, '지출 정보를 불러오지 못했습니다.'));
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [loadData]);

  useEffect(() => {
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
  }, [currencyAttempt]);

  const settlementCurrency = tripMeta.settlementCurrency || SETTLEMENT_CURRENCY;
  const currencyAllowed =
    form.expense_currency === settlementCurrency ||
    canSubmitCurrency(form.expense_currency, currencyStatus, currencies);
  const currencyOptions = currencySelectOptions(currencyStatus, currencies, form.expense_currency);

  function retryCurrencies() {
    setCurrencyStatus('loading');
    setCurrencyAttempt((current) => current + 1);
  }

  function updateField(event) {
    const { name, value } = event.target;
    setForm((current) => ({ ...current, [name]: value }));
  }

  function toggleParticipant(key) {
    setSelectedParticipants((current) => (
      current.includes(key) ? current.filter((item) => item !== key) : [...current, key]
    ));
  }

  function resetExpenseForm(currencyOverride) {
    setEditingId(null);
    setForm({
      description: '',
      category: '',
      original_amount: '',
      expense_currency: currencyOverride || settlementCurrency,
      paid_at: new Date().toISOString().slice(0, 10),
      paid_by: participants[0]?.key || '',
    });
    setSelectedParticipants(participants.map((m) => m.key));
  }

  function hasInactiveMember(item) {
    const active = new Set(participants.map(m => Number(m.user_id)));
    return !active.has(Number(item.paid_by_id)) || (item.participant_ids || []).some(id => !active.has(Number(id)));
  }

  function startEdit(item) {
    if (hasInactiveMember(item)) { setError('추방된 참가자의 분담 기록이 포함된 지출은 수정할 수 없습니다.'); return; }
    setError('');
    setNotice('');
    setEditingId(item.id);
    const payerMatch = participants.find(
      (m) => Number(m.user_id) === Number(item.paid_by_id),
    );
    const splitIds = Array.isArray(item.participant_ids) ? item.participant_ids : [];
    const matchedKeys = participants
      .filter((m) => splitIds.map(Number).includes(Number(m.user_id)))
      .map((m) => m.key);
    setForm({
      description: item.description || '',
      category: EXPENSE_CATEGORIES.some(c => c.value === item.category) ? item.category : 'other',
      original_amount: String(item.original_amount ?? ''),
      expense_currency: item.expense_currency || settlementCurrency,
      paid_at: String(item.paid_at || '').slice(0, 10),
      paid_by: payerMatch?.key || participants[0]?.key || '',
    });
    setSelectedParticipants(matchedKeys.length > 0 ? matchedKeys : participants.map((m) => m.key));
    formPanelRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  function cancelEdit() {
    setError('');
    setNotice('');
    resetExpenseForm();
  }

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
      setInviteNotice('초대를 보냈습니다. 상대방의 수락을 기다려 주세요.');
    } catch (err) {
      setInviteError(inviteErrorText(err));
    } finally {
      setInviting(false);
    }
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (savingRef.current) return;
    setError('');
    setNotice('');
    if (!currencyAllowed) {
      setError('지원 여부가 확인된 결제 통화를 선택해 주세요.');
      return;
    }
    if (!EXPENSE_CATEGORIES.some(c => c.value === form.category)) {
      setError('지출 카테고리를 선택해 주세요.');
      return;
    }
    if (!form.paid_by) {
      setError('결제자를 선택해 주세요.');
      return;
    }
    if (!selectedParticipants.length) {
      setError('분담 참가자를 한 명 이상 선택해 주세요.');
      return;
    }

    savingRef.current = true;
    setSaving(true);
    const wasEditingId = editingId;
    const payload = {
      description: form.description.trim(),
      category: form.category,
      original_amount: Number(form.original_amount),
      expense_currency: form.expense_currency.trim().toUpperCase(),
      paid_at: form.paid_at,
      paid_by: form.paid_by,
      participants: selectedParticipants,
    };
    try {
      if (wasEditingId != null) {
        await updateExpense(tripId, wasEditingId, payload);
        resetExpenseForm();
        setNotice('지출 내역이 수정되었습니다.');
      } else {
        await addExpense(tripId, payload);
        setForm((current) => ({ ...current, description: '', category: '', original_amount: '' }));
        setNotice('지출이 등록되었습니다.');
      }
      try {
        await loadData();
      } catch {
        setError(wasEditingId != null
          ? '지출은 수정되었지만 목록을 갱신하지 못했습니다. 새로고침 버튼을 눌러 주세요.'
          : '지출은 등록되었지만 목록을 갱신하지 못했습니다. 새로고침 버튼을 눌러 주세요.');
      }
    } catch (err) {
      setError(expenseApiError(err, wasEditingId != null ? '지출 수정에 실패했습니다.' : '지출 등록에 실패했습니다.'));
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  async function handleDelete(item) {
    if (!window.confirm(`‘${item.description}’ 지출 내역을 삭제할까요?`)) return;
    setError('');
    setNotice('');
    setDeletingId(item.id);
    try {
      await deleteExpense(tripId, item.id);
      if (editingId === item.id) {
        resetExpenseForm();
      }
      setNotice('지출 내역이 삭제되었습니다.');
      await loadData();
    } catch (err) {
      setError(expenseApiError(err, '지출 삭제에 실패했습니다.'));
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <div className="expense-page">
      <Link to={PATHS.trips} className="feature-page__back"><ArrowLeft size={16} /> 내 여행으로 돌아가기</Link>
      <PageHeader
        eyebrow="TRIP EXPENSES"
        title={tripMeta.tripName ? `${tripMeta.tripName} · 지출 내역` : '지출 내역'}
        description={`정산 통화: ${settlementCurrency} · 등록한 지출은 MySQL 데이터베이스에 저장됩니다.`}
        action={
          <div className="expense-page__top-actions">
            <Button to={PATHS.settlement(tripId)} icon={ArrowLeftRight}>자동 정산 보기</Button>
            <Button icon={RefreshCw} variant="secondary" disabled={loading} onClick={() => loadData().catch(err => setError(expenseApiError(err, "새로고침에 실패했습니다.")))}>새로고침</Button>
          </div>
        }
      />

      <Card as="section" className="expense-participants-card">
        <div className="expense-participants-card__head">
          <h2><UsersRound size={18} style={{ verticalAlign: 'text-bottom', marginRight: 6 }} />참가자 ({participants.length}명)</h2>
          <span>초대를 수락한 현재 참가자 목록입니다.</span>
        </div>
        <div className="expense-participant-chips">
          {participants.map((member) => (
            <span className="expense-participant-chip" key={member.key}>
              <strong>{member.user_name}</strong>
              {member.user_email && <small>{member.user_email}</small>}
            </span>
          ))}
        </div>
        {tripMeta.ownerId === user?.user_id && (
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
              {inviting ? '초대 중…' : '초대 보내기'}
            </Button>
          </form>
        )}
        {inviteError && <p className="expense-message expense-message--error" role="alert">{inviteError}</p>}
        {inviteNotice && <p className="expense-message" role="status">{inviteNotice}</p>}
      </Card>

      <div className="expense-page__grid" ref={formPanelRef}>
        <Card className={`expense-panel${editingId != null ? ' expense-panel--editing' : ''}`}>
          <div className="expense-panel__heading">
            <span className="expense-panel__icon">{editingId != null ? <Pencil size={18} /> : <Plus size={18} />}</span>
            <div>
              <h2>{editingId != null ? '지출 수정' : '새 지출 등록'}</h2>
              <p>결제일 기준 환율로 {settlementCurrency} 정산 금액을 다시 계산합니다.</p>
            </div>
          </div>
          <form className="expense-form" onSubmit={handleSubmit}>
            <Input label="지출 내용" name="description" value={form.description} onChange={updateField} placeholder="예: 호텔 숙박비" maxLength={50} disabled={saving} required />
            <Select label="지출 카테고리" name="category" value={form.category}
              onChange={updateField} options={[{ value: '', label: '카테고리 선택', disabled: true }, ...EXPENSE_CATEGORIES]}
              disabled={saving} required />
            <div className="expense-form__row">
              <Input label="결제 금액" name="original_amount" type="number" min="0.0001" step="0.0001" value={form.original_amount} onChange={updateField} placeholder="예: 100" disabled={saving} required />
              <div className="currency-picker">
                <Select label="결제 통화" name="expense_currency" value={form.expense_currency}
                  onChange={updateField} options={currencyOptions} disabled={saving}
                  error={!currencyAllowed ? `통화를 다시 확인하거나 ${settlementCurrency}를 선택해 주세요.` : undefined}
                  helper={`정산 통화: ${settlementCurrency} · 결제일 기준 환율 자동 적용`} required />
                {currencyStatus === 'loading' && <p className="currency-picker__status" role="status">지원 통화 목록 조회 중… ({settlementCurrency}는 선택 가능)</p>}
                {currencyStatus === 'error' && <>
                  <p className="currency-picker__status" role="alert">외화 목록을 불러오지 못했습니다. {settlementCurrency} 지출은 등록할 수 있습니다.</p>
                  <button className="currency-picker__retry" type="button" onClick={retryCurrencies} disabled={saving}>통화 목록 다시 조회</button>
                </>}
              </div>
            </div>
            <Input label="결제일" name="paid_at" type="date" value={form.paid_at} onChange={updateField} disabled={saving} required />
            <Select
              label="결제자"
              name="paid_by"
              value={form.paid_by}
              onChange={updateField}
              options={participants.map((m) => ({
                value: m.key,
                label: m.user_email ? `${m.user_name} (${m.user_email})` : m.user_name,
              }))}
              disabled={saving || participants.length === 0}
              required
            />
            <div className="expense-split-box">
              <div className="expense-split-box__head">
                <span className="expense-split-box__label">분담 참가자 ({selectedParticipants.length}명)</span>
                <button
                  type="button"
                  className="expense-split-box__all"
                  onClick={() => setSelectedParticipants(participants.map((m) => m.key))}
                  disabled={saving}
                >
                  전체 선택
                </button>
              </div>
              <div className="expense-split-list">
                {participants.map((m) => {
                  const checked = selectedParticipants.includes(m.key);
                  return (
                    <label
                      key={m.key}
                      className={`expense-split-item${checked ? ' expense-split-item--checked' : ''}`}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleParticipant(m.key)}
                        disabled={saving}
                      />
                      <span>{m.user_name}</span>
                    </label>
                  );
                })}
              </div>
            </div>
            <div className="expense-form__actions">
              <Button type="submit" disabled={saving || !currencyAllowed || participants.length === 0}>
                {editingId != null ? (saving ? '수정 중...' : '수정 저장') : (saving ? '등록 중...' : '지출 등록')}
              </Button>
              {editingId != null && (
                <Button variant="secondary" onClick={cancelEdit} disabled={saving}>
                  수정 취소
                </Button>
              )}
            </div>
          </form>
        </Card>

        <Card className="expense-panel">
          <div className="expense-panel__heading">
            <span className="expense-panel__icon"><Receipt size={18} /></span>
            <div><h2>등록된 지출 ({items.length}건)</h2><p>MySQL에 저장된 지출 목록입니다.</p></div>
            <button className="expense-refresh" type="button" onClick={() => loadData().catch((err) => setError(expenseApiError(err, '새로고침에 실패했습니다.')))} aria-label="지출 목록 새로고침"><RefreshCw size={17} /></button>
          </div>
          {loading ? <p className="expense-empty">지출 목록을 불러오는 중입니다.</p> :
            items.length === 0 ? <p className="expense-empty">아직 등록된 지출이 없습니다.</p> :
            <ul className="expense-list">
              {items.map((item) => (
                <li
                  key={item.id}
                  className={`expense-list__item${editingId === item.id ? ' expense-list__item--editing' : ''}`}
                >
                  <div className="expense-list__info">
                    <strong>{item.description}</strong>
                    <small>{expenseCategoryLabel(item.category)} · {item.paid_by} 결제 · {String(item.paid_at).slice(0, 10)} · 분담: {(item.participants || []).join(', ')}</small>
                  </div>
                  <div className="expense-list__right">
                    <div className="expense-list__amounts">
                      <strong>{formatMoney(item.amount, settlementCurrency)}</strong>
                      {item.expense_currency !== settlementCurrency && (
                        <small>{formatMoney(item.original_amount, item.expense_currency)}</small>
                      )}
                    </div>
                    <button
                      type="button"
                      className="expense-edit-btn"
                      aria-label={`${item.description} 수정`}
                      title={hasInactiveMember(item) ? "추방된 참가자의 정산 기록을 보존하기 위해 수정할 수 없습니다." : "지출 수정"}
                      disabled={saving || deletingId === item.id || hasInactiveMember(item)}
                      onClick={() => startEdit(item)}
                    >
                      <Pencil size={15} aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      className="expense-delete-btn"
                      aria-label={`${item.description} 삭제`}
                      disabled={saving || deletingId === item.id}
                      onClick={() => handleDelete(item)}
                    >
                      <Trash2 size={15} aria-hidden="true" />
                    </button>
                  </div>
                </li>
              ))}
            </ul>}
        </Card>
      </div>
      {error && <p className="expense-message expense-message--error" role="alert">{error}</p>}
      {notice && <p className="expense-message" role="status">{notice}</p>}
    </div>
  );
}

export default function ExpensesPage() {
  const { tripId } = useParams();
  const { user } = useAuth();
  const permitted = user && /^[1-9][0-9]*$/.test(tripId);
  if (!permitted) {
    return <PageHeader title="이 여행 지출을 열 수 없습니다" action={<Button to={PATHS.trips}>내 여행으로</Button>} />;
  }
  return <TripExpensesContent key={`${user?.user_id}:${tripId}`} tripId={tripId} />;
}
