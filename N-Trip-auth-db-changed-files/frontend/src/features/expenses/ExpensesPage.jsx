import { useCallback, useEffect, useRef, useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import { ArrowLeft, RefreshCw, Receipt, Plus } from 'lucide-react';
import PageHeader from '../../components/ui/PageHeader.jsx';
import Button from '../../components/ui/Button.jsx';
import Card from '../../components/ui/Card.jsx';
import Input from '../../components/ui/Input.jsx';
import Select from '../../components/ui/Select.jsx';
import { PATHS } from '../../routes/paths.js';
import { addExpense, createExpenseBook, getExpenses } from '../../services/expenseService.js';

import { getCurrencies } from '../../services/currencyService.js';
import { SETTLEMENT_CURRENCY, canSubmitCurrency, currencySelectOptions } from '../../utils/currencyOptions.js';

const DEFAULT_PARTICIPANTS = ['user1', 'user2'];

function formatMoney(value, currency = 'KRW') {
  return new Intl.NumberFormat('ko-KR', {
    style: 'currency',
    currency,
    maximumFractionDigits: 2,
  }).format(Number(value) || 0);
}

export default function ExpensesPage() {
  const { tripId } = useParams();
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const savingRef = useRef(false);
  const [currencyStatus, setCurrencyStatus] = useState('loading');
  const [currencies, setCurrencies] = useState([]);
  const [currencyAttempt, setCurrencyAttempt] = useState(0);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [form, setForm] = useState({
    description: '',
    original_amount: '',
    expense_currency: SETTLEMENT_CURRENCY,
    paid_at: new Date().toISOString().slice(0, 10),
    paid_by: DEFAULT_PARTICIPANTS[0],
    participants: DEFAULT_PARTICIPANTS.join(', '),
  });

  const loadExpenses = useCallback(async () => {
    const result = await getExpenses(tripId);
    setItems(result.expenses || []);
  }, [tripId]);

  useEffect(() => {
    let active = true;
    async function initialize() {
      setLoading(true);
      setError('');
      try {
        try {
          await createExpenseBook(tripId, DEFAULT_PARTICIPANTS, 'KRW');
        } catch (err) {
          // Preserve compatibility with earlier backends that returned 409 for an existing book.
          if (!String(err.message).includes('(409)')) throw err;
        }
        const result = await getExpenses(tripId);
        if (active) setItems(result.expenses || []);
      } catch (err) {
        if (active) setError(err.message || '지출 정보를 불러오지 못했습니다.');
      } finally {
        if (active) setLoading(false);
      }
    }
    initialize();
    return () => { active = false; };
  }, [tripId]);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    // The upstream request has a 10-second timeout; allow transport overhead.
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

  const currencyAllowed = canSubmitCurrency(form.expense_currency, currencyStatus, currencies);
  const currencyOptions = currencySelectOptions(currencyStatus, currencies, form.expense_currency);

  function retryCurrencies() {
    setCurrencyStatus('loading');
    setCurrencyAttempt((current) => current + 1);
  }

  function updateField(event) {
    const { name, value } = event.target;
    setForm((current) => ({ ...current, [name]: value }));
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
    const participants = form.participants.split(',').map((value) => value.trim()).filter(Boolean);
    if (!participants.length || new Set(participants).size !== participants.length) {
      setError('분담 참가자 ID를 쉼표로 구분해 중복 없이 입력해 주세요.');
      return;
    }
    if (!participants.includes(form.paid_by)) {
      setError('결제자는 분담 참가자 목록에도 포함되어야 합니다.');
      return;
    }
    savingRef.current = true;
    setSaving(true);
    try {
      await addExpense(tripId, {
        description: form.description.trim(),
        original_amount: Number(form.original_amount),
        expense_currency: form.expense_currency.trim().toUpperCase(),
        paid_at: form.paid_at,
        paid_by: form.paid_by.trim(),
        participants,
      });
      setForm((current) => ({ ...current, description: '', original_amount: '' }));
      setNotice('지출이 등록되었습니다.');
      // A refresh failure must not be reported as a failed registration.
      try { await loadExpenses(); }
      catch { setError('지출은 등록되었지만 목록을 갱신하지 못했습니다. 새로고침 버튼을 눌러 주세요.'); }
    } catch (err) {
      setError(err.message || '지출 등록에 실패했습니다.');
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  return (
    <div className="expense-page">
      <Link to={PATHS.dashboard} className="feature-page__back"><ArrowLeft size={16} /> 대시보드로 돌아가기</Link>
      <PageHeader
        eyebrow="TRIP EXPENSES"
        title="지출 내역"
        description={`여행 ID: ${tripId} · 등록한 지출은 MySQL 데이터베이스에 저장됩니다.`}
      />

      <div className="expense-page__grid">
        <Card className="expense-panel">
          <div className="expense-panel__heading">
            <span className="expense-panel__icon"><Plus size={18} /></span>
            <div><h2>새 지출 등록</h2><p>결제일 기준 환율로 KRW 정산 금액을 계산합니다.</p></div>
          </div>
          <form className="expense-form" onSubmit={handleSubmit}>
            <Input label="지출 내용" name="description" value={form.description} onChange={updateField} placeholder="예: 호텔 숙박비" maxLength={50} disabled={saving} required />
            <div className="expense-form__row">
              <Input label="결제 금액" name="original_amount" type="number" min="0.0001" step="0.0001" value={form.original_amount} onChange={updateField} placeholder="예: 100" disabled={saving} required />
              <div className="currency-picker">
                <Select label="결제 통화" name="expense_currency" value={form.expense_currency}
                  onChange={updateField} options={currencyOptions} disabled={saving}
                  error={!currencyAllowed ? '통화를 다시 확인하거나 KRW를 선택해 주세요.' : undefined}
                  helper="정산 통화: KRW · 결제일 기준 환율 자동 적용" required />
                {currencyStatus === 'loading' && <p className="currency-picker__status" role="status">지원 통화 목록 조회 중… (KRW는 선택 가능)</p>}
                {currencyStatus === 'error' && <>
                  <p className="currency-picker__status" role="alert">외화 목록을 불러오지 못했습니다. KRW 지출은 등록할 수 있습니다.</p>
                  <button className="currency-picker__retry" type="button" onClick={retryCurrencies} disabled={saving}>통화 목록 다시 조회</button>
                </>}
              </div>
            </div>
            <Input label="결제일" name="paid_at" type="date" value={form.paid_at} onChange={updateField} disabled={saving} required />
            <div className="expense-form__row">
              <Input label="결제자 ID" name="paid_by" value={form.paid_by} onChange={updateField} disabled={saving} required />
              <Input label="분담 참가자 ID (쉼표로 구분)" name="participants" value={form.participants} onChange={updateField} helper="예: user1, user2" disabled={saving} required />
            </div>
            <p className="expense-form__hint">공유 로컬 데모 여행입니다. 테스트 참가자 ID(user1, user2)만 사용하며, 실제 회원 계정의 여행·지출과는 별개입니다.</p>
            <Button type="submit" disabled={saving || !currencyAllowed}>{saving ? '등록 중...' : '지출 등록'}</Button>
          </form>
        </Card>

        <Card className="expense-panel">
          <div className="expense-panel__heading">
            <span className="expense-panel__icon"><Receipt size={18} /></span>
            <div><h2>등록된 지출</h2><p>MySQL에 저장된 지출 목록입니다.</p></div>
            <button className="expense-refresh" type="button" onClick={() => loadExpenses().catch((err) => setError(err.message))} aria-label="지출 목록 새로고침"><RefreshCw size={17} /></button>
          </div>
          {loading ? <p className="expense-empty">지출 목록을 불러오는 중입니다.</p> :
            items.length === 0 ? <p className="expense-empty">아직 등록된 지출이 없습니다.</p> :
            <ul className="expense-list">
              {items.map((item) => (
                <li key={item.id}>
                  <div><strong>{item.description}</strong><small>{item.paid_by} 결제 · 분담: {(item.participants || []).join(', ')}</small></div>
                  <strong>{formatMoney(item.amount)}</strong>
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
