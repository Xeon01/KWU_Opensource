import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, ArrowRight, CheckCircle2, Receipt, RefreshCw } from 'lucide-react';
import Badge from '../../components/ui/Badge.jsx';
import Button from '../../components/ui/Button.jsx';
import Card from '../../components/ui/Card.jsx';
import EmptyState from '../../components/ui/EmptyState.jsx';
import PageHeader from '../../components/ui/PageHeader.jsx';
import { useAuth } from '../../contexts/AuthContext.jsx';
import { PATHS } from '../../routes/paths.js';
import { getSettlement } from '../../services/expenseService.js';
import './settlement.css';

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

function settlementError(err) {
  switch (err?.status) {
    case 401:
      return '로그인 상태를 다시 확인해 주세요.';
    case 403:
      return '이 여행 정산 내역에 접근할 권한이 없습니다.';
    case 404:
      return '여행 정보를 찾지 못했습니다.';
    default:
      return '정산 정보를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.';
  }
}

function TripSettlementContent({ tripId }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);

  const load = useCallback((signal) => {
    setLoading(true);
    setError('');
    return getSettlement(tripId, { signal })
      .then((res) => {
        if (!signal?.aborted) setData(res);
      })
      .catch((err) => {
        if (!signal?.aborted) setError(settlementError(err));
      })
      .finally(() => {
        if (!signal?.aborted) setLoading(false);
      });
  }, [tripId]);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, [load, attempt]);

  const currency = data?.settlement_currency || 'KRW';
  const participants = data?.participants || [];
  const transfers = data?.transfers || [];
  const minimumGuaranteed = data?.minimum_guaranteed !== false;

  return (
    <div className="feature-page settlement-page">
      <Link to={PATHS.trips} className="feature-page__back"><ArrowLeft size={16} /> 내 여행으로 돌아가기</Link>
      <PageHeader
        eyebrow="AUTO SETTLEMENT"
        title={data?.trip_name ? `${data.trip_name} · 자동 정산` : '자동 정산'}
        description={`정산 통화: ${currency} · ${minimumGuaranteed ? "최소 횟수의 직접 송금" : "직접 송금"}으로 계산한 결과입니다.`}
        action={
          <div className="settlement-page__actions">
            <Button to={PATHS.expenses(tripId)} icon={Receipt}>지출 관리</Button>
            <Button variant="secondary" icon={RefreshCw} onClick={() => setAttempt((v) => v + 1)} disabled={loading}>
              새로고침
            </Button>
          </div>
        }
      />

      {error && (
        <Card>
          <p role="alert">{error}</p>
          <Button variant="secondary" onClick={() => setAttempt((v) => v + 1)}>다시 시도</Button>
        </Card>
      )}

      {!error && loading && !data && <p role="status">정산 결과를 계산하는 중입니다…</p>}

      {!error && data && (
        <>
          <section className="settlement-stats" aria-label="정산 요약">
            <Card className="settlement-stat">
              <span>총 지출 금액</span>
              <strong>{formatMoney(data.total_amount, currency)}</strong>
            </Card>
            <Card className="settlement-stat">
              <span>지출 건수</span>
              <strong>{data.expense_count}건</strong>
            </Card>
            <Card className="settlement-stat">
              <span>참여 인원</span>
              <strong>{participants.length}명</strong>
            </Card>
            <Card className="settlement-stat">
              <span>{minimumGuaranteed ? "최소 송금 횟수" : "송금 횟수"}</span>
              <strong>{transfers.length}회</strong>
            </Card>
          </section>

          <div className="settlement-grid">
            <Card as="section" className="settlement-card">
              <div className="settlement-card__head">
                <h2>자동 정산 송금 안내</h2>
                <p>보낼 금액을 받을 사람에게 직접 송금하면 정산됩니다.</p>
              </div>
              {transfers.length === 0 ? (
                <EmptyState
                  icon={CheckCircle2}
                  title={data.expense_count === 0 ? '아직 등록된 지출이 없습니다' : '추가 송금이 필요하지 않습니다'}
                  description={data.expense_count === 0
                    ? '지출 관리에서 지출을 등록하면 자동 정산 결과를 확인할 수 있습니다.'
                    : '모든 참가자의 정산 잔액이 0원으로 균형을 이룹니다.'}
                  action="지출 관리로 이동"
                  to={PATHS.expenses(tripId)}
                />
              ) : (
                <ul className="settlement-transfers">
                  {transfers.map((item, idx) => (
                    <li className="settlement-transfer" key={`${item.from_key}-${item.to_key}-${idx}`}>
                      <span className="settlement-transfer__route">
                        <strong>{item.from_name}</strong>
                        <ArrowRight size={16} aria-hidden="true" />
                        <strong>{item.to_name}</strong>
                      </span>
                      <strong className="settlement-transfer__amount">
                        {formatMoney(item.amount, currency)}
                      </strong>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card as="section" className="settlement-card">
              <div className="settlement-card__head">
                <h2>참가자별 정산 요약</h2>
                <p>내가 낸 돈과 부담해야 할 몫의 차액입니다.</p>
              </div>
              <ul className="settlement-people">
                {participants.map((person) => {
                  const bal = Number(person.balance) || 0;
                  const balanceClass =
                    bal > 0
                      ? 'settlement-person__balance--plus'
                      : bal < 0
                        ? 'settlement-person__balance--minus'
                        : 'settlement-person__balance--zero';
                  return (
                    <li className="settlement-person" key={person.key}>
                      <div className="settlement-person__top">
                        <div className="settlement-person__identity">
                          <strong>{person.user_name}{person.active === false ? " (추방됨)" : ""}</strong>
                          {person.user_email && <small>{person.user_email}</small>}
                        </div>
                        <strong className={balanceClass}>
                          {bal > 0 && `+${formatMoney(bal, currency)} 받을 금액`}
                          {bal < 0 && `-${formatMoney(Math.abs(bal), currency)} 보낼 금액`}
                          {bal === 0 && <Badge tone="mint">정산 완료</Badge>}
                        </strong>
                      </div>
                      <div className="settlement-person__nums">
                        <span>결제: {formatMoney(person.paid, currency)}</span>
                        <span>부담: {formatMoney(person.owed, currency)}</span>
                      </div>
                    </li>
                  );
                })}
              </ul>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}

export default function SettlementPage() {
  const { tripId } = useParams();
  const { user } = useAuth();
  const permitted = user && /^[1-9][0-9]*$/.test(tripId);
  if (!permitted) {
    return <PageHeader title="이 여행 정산을 열 수 없습니다" action={<Button to={PATHS.trips}>내 여행으로</Button>} />;
  }
  return <TripSettlementContent key={`${user?.user_id}:${tripId}`} tripId={tripId} />;
}
