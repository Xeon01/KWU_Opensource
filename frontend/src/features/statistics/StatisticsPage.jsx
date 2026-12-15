import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, RefreshCw } from 'lucide-react';
import Button from '../../components/ui/Button.jsx';
import Card from '../../components/ui/Card.jsx';
import EmptyState from '../../components/ui/EmptyState.jsx';
import PageHeader from '../../components/ui/PageHeader.jsx';
import { useAuth } from '../../contexts/AuthContext.jsx';
import { PATHS } from '../../routes/paths.js';
import { getExpenses, getSettlement } from '../../services/expenseService.js';
import { getScheduleCategories, getTripSchedules } from '../../services/scheduleService.js';
import './statistics.css';

const SLICE_COLORS = ['#087f73', '#3b82f6', '#f97316', '#8b5cf6', '#ec4899', '#64748b'];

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

function statsError(err) {
  switch (err?.status) {
    case 401:
      return '로그인 상태를 다시 확인해 주세요.';
    case 403:
      return '이 여행 통계에 접근할 권한이 없습니다.';
    case 404:
      return '여행 정보를 찾지 못했습니다.';
    default:
      return '통계 데이터를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.';
  }
}

function TripStatisticsContent({ tripId }) {
  const { user } = useAuth();
  const [scope, setScope] = useState("all");
  const [settlement, setSettlement] = useState(null);
  const [allExpenses, setExpenses] = useState([]);
  const [allSchedules, setSchedules] = useState([]);
  const [categories, setCategories] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError('');
    Promise.all([
      getSettlement(tripId, { signal: controller.signal }),
      getExpenses(tripId, { signal: controller.signal }),
      getTripSchedules(tripId, { signal: controller.signal }),
      getScheduleCategories({ signal: controller.signal }),
    ])
      .then(([setRes, expRes, schedRes, catRes]) => {
        if (controller.signal.aborted) return;
        setSettlement(setRes);
        setExpenses(expRes.expenses || []);
        setSchedules(schedRes);
        setCategories(catRes || []);
      })
      .catch((err) => {
        if (!controller.signal.aborted) setError(statsError(err));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [tripId, attempt]);

  const currency = settlement?.settlement_currency || 'KRW';
  const personal = scope === 'mine';
  const expenses = personal ? allExpenses.filter(item => Number(item.paid_by_id) === Number(user?.user_id)) : allExpenses;
  const schedules = personal ? allSchedules.filter(item => Number(item.created_by_id) === Number(user?.user_id)) : allSchedules;
  const allPeople = settlement?.participants || [];
  const people = personal ? allPeople.filter(p => Number(p.user_id) === Number(user?.user_id)) : allPeople;
  const totalAmount = expenses.reduce((sum,item) => sum + (Number(item.amount) || 0), 0);
  const avgPerPerson = people.length > 0 ? totalAmount / people.length : 0;

  // 1. Expenses grouped by description (top 5 + 기타)
  const byItemMap = new Map();
  for (const item of expenses) {
    const label = String(item.description || '기타').trim() || '기타';
    byItemMap.set(label, (byItemMap.get(label) || 0) + (Number(item.amount) || 0));
  }
  const sortedItems = [...byItemMap.entries()].sort((a, b) => b[1] - a[1]);
  const topItems = sortedItems.slice(0, 5);
  const otherTotal = sortedItems.slice(5).reduce((sum, [, val]) => sum + val, 0);
  if (otherTotal > 0) topItems.push(['기타 항목', otherTotal]);

  const donutStops = [];
  let cursorPct = 0;
  const itemSlices = topItems.map(([label, amount], idx) => {
    const pct = totalAmount > 0 ? (amount / totalAmount) * 100 : 0;
    const color = SLICE_COLORS[idx % SLICE_COLORS.length];
    const start = cursorPct;
    cursorPct += pct;
    donutStops.push(`${color} ${start.toFixed(2)}% ${cursorPct.toFixed(2)}%`);
    return { label, amount, pct, color };
  });
  const donutGradient = donutStops.length > 0
    ? `conic-gradient(${donutStops.join(', ')})`
    : 'conic-gradient(#e8eeeb 0% 100%)';

  const topExpenseLabel = sortedItems[0]
    ? `${sortedItems[0][0]} (${formatMoney(sortedItems[0][1], currency)})`
    : '없음';

  // 2. Max paid/owed for personal comparison bars
  const maxPersonVal = Math.max(
    1,
    ...people.map((p) => Math.max(Number(p.paid) || 0, Number(p.owed) || 0)),
  );

  // 3. Expenses by payment currency
  const byCurrencyMap = new Map();
  for (const item of expenses) {
    const code = item.expense_currency || currency;
    const prev = byCurrencyMap.get(code) || { count: 0, original: 0, converted: 0 };
    byCurrencyMap.set(code, {
      count: prev.count + 1,
      original: prev.original + (Number(item.original_amount) || 0),
      converted: prev.converted + (Number(item.amount) || 0),
    });
  }
  const currencyRows = [...byCurrencyMap.entries()];

  // 4. Daily spending trend
  const byDateMap = new Map();
  for (const item of expenses) {
    const day = String(item.paid_at || '').slice(0, 10);
    if (!day) continue;
    byDateMap.set(day, (byDateMap.get(day) || 0) + (Number(item.amount) || 0));
  }
  const dailyRows = [...byDateMap.entries()].sort(([a], [b]) => a.localeCompare(b));
  const maxDaily = Math.max(1, ...dailyRows.map(([, val]) => val));

  // 5. Schedule category distribution
  const catLookup = new Map(categories.map((c) => [c.code, c]));
  const schedCatMap = new Map();
  for (const sched of schedules) {
    const code = sched.category || 'general';
    schedCatMap.set(code, (schedCatMap.get(code) || 0) + 1);
  }
  const schedCatRows = [...schedCatMap.entries()]
    .sort((a, b) => b[1] - a[1])
    .map(([code, count]) => ({
      code,
      label: catLookup.get(code)?.label || code,
      color: catLookup.get(code)?.default_color || '#087f73',
      count,
    }));
  const maxSchedCat = Math.max(1, ...schedCatRows.map((r) => r.count));

  return (
    <div className="feature-page stats-page">
      <Link to={PATHS.trips} className="feature-page__back"><ArrowLeft size={16} /> 내 여행으로 돌아가기</Link>
      <PageHeader
        eyebrow="TRIP STATISTICS"
        title={settlement?.trip_name ? `${settlement.trip_name} · 여행 통계` : '여행 통계'}
        description={`정산 통화: ${currency} · 실제 등록된 지출과 일정을 기준으로 통계를 집계합니다.`}
        action={
          <div className="stats-page__actions">
            <Button aria-pressed={!personal} variant={!personal ? "primary" : "secondary"} onClick={() => setScope("all")}>전체 통계</Button>
            <Button aria-pressed={personal} variant={personal ? "primary" : "secondary"} onClick={() => setScope("mine")}>내 통계</Button>
            <Button variant="secondary" icon={RefreshCw} onClick={() => setAttempt((v) => v + 1)} disabled={loading}>새로고침</Button>
          </div>
        }
      />

      {error && (
        <Card>
          <p role="alert">{error}</p>
          <Button variant="secondary" onClick={() => setAttempt((v) => v + 1)}>다시 시도</Button>
        </Card>
      )}

      {!error && loading && !settlement && <p role="status">여행 통계를 집계하는 중입니다…</p>}

      {!error && settlement && (
        <>
          <section className="stats-kpis" aria-label="핵심 지출 지표">
            <Card className="stats-kpi">
              <span>{personal ? "내 결제 금액" : "총 지출 금액"}</span>
              <strong>{formatMoney(totalAmount, currency)}</strong>
            </Card>
            <Card className="stats-kpi">
              <span>{personal ? "내 부담액" : "1인 평균 부담액"}</span>
              <strong>{formatMoney(personal ? people[0]?.owed : avgPerPerson, currency)}</strong>
            </Card>
            <Card className="stats-kpi">
              <span>지출 건수 / 일정 수</span>
              <strong>{expenses.length}건 / {schedules.length}건</strong>
            </Card>
            <Card className="stats-kpi">
              <span>최다 지출 항목</span>
              <strong>{topExpenseLabel}</strong>
            </Card>
          </section>

          <div className="stats-charts-grid">
            <Card as="section" className="stats-panel">
              <div className="stats-panel__head">
                <h2>항목별 지출 비중</h2>
                <p>지출 내역별 비중과 금액입니다.</p>
              </div>
              {itemSlices.length === 0 ? (
                <EmptyState title="지출 내역이 없습니다" description="지출을 등록하면 항목별 차트가 표시됩니다." action="지출 등록하기" to={PATHS.expenses(tripId)} />
              ) : (
                <div className="stats-donut-layout">
                  <div className="stats-donut" style={{ background: donutGradient }} aria-hidden="true">
                    <div className="stats-donut__hole">{formatMoney(totalAmount, currency)}</div>
                  </div>
                  <ul className="stats-legend">
                    {itemSlices.map((slice) => (
                      <li key={slice.label}>
                        <span className="stats-legend__left">
                          <span className="stats-legend__dot" style={{ background: slice.color }} />
                          <span>{slice.label}</span>
                        </span>
                        <strong>{slice.pct.toFixed(1)}% · {formatMoney(slice.amount, currency)}</strong>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </Card>

            <Card as="section" className="stats-panel">
              <div className="stats-panel__head">
                <h2>{personal ? "내 결제 vs 부담 금액" : "개인별 결제 vs 부담 비교"}</h2>
                <p>초록색은 결제한 금액, 노란색은 본인이 부담해야 하는 금액입니다.</p>
              </div>
              <div className="stats-bars">
                {people.map((p) => {
                  const paidPct = ((Number(p.paid) || 0) / maxPersonVal) * 100;
                  const owedPct = ((Number(p.owed) || 0) / maxPersonVal) * 100;
                  return (
                    <div className="stats-bar-row" key={p.key}>
                      <div className="stats-bar-row__head">
                        <strong>{p.user_name}{p.active === false ? " (추방됨)" : ""}</strong>
                        <small>결제 {formatMoney(p.paid, currency)} / 부담 {formatMoney(p.owed, currency)}</small>
                      </div>
                      <div className="stats-track" title={`결제 ${formatMoney(p.paid, currency)}`}>
                        <div className="stats-fill" style={{ width: `${paidPct}%` }} />
                      </div>
                      <div className="stats-track" title={`부담 ${formatMoney(p.owed, currency)}`}>
                        <div className="stats-fill stats-fill--secondary" style={{ width: `${owedPct}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            </Card>

            <Card as="section" className="stats-panel">
              <div className="stats-panel__head">
                <h2>일자별 지출 추이</h2>
                <p>결제일 기준 하루 지출 합계입니다.</p>
              </div>
              {dailyRows.length === 0 ? (
                <p>아직 집계할 날짜별 지출이 없습니다.</p>
              ) : (
                <div className="stats-bars">
                  {dailyRows.map(([day, val]) => (
                    <div className="stats-bar-row" key={day}>
                      <div className="stats-bar-row__head">
                        <strong>{day}</strong>
                        <span>{formatMoney(val, currency)}</span>
                      </div>
                      <div className="stats-track">
                        <div className="stats-fill" style={{ width: `${(val / maxDaily) * 100}%` }} />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Card>

            <Card as="section" className="stats-panel">
              <div className="stats-panel__head">
                <h2>결제 통화 · 일정 카테고리 분포</h2>
                <p>{personal ? "내가 결제한 지출과 내가 등록한 일정 기준입니다." : "전체 결제 통화별 합계와 일정 분류 비율입니다."}</p>
              </div>
              {currencyRows.length > 0 && (
                <ul className="stats-currency-list">
                  {currencyRows.map(([code, row]) => (
                    <li key={code}>
                      <div>
                        <strong>{code}</strong> <small>({row.count}건)</small>
                      </div>
                      <div>
                        <strong>{formatMoney(row.converted, currency)}</strong>
                        {code !== currency && <small> · 원금 {formatMoney(row.original, code)}</small>}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
              {schedCatRows.length === 0 ? (
                <p>등록된 일정이 없습니다.</p>
              ) : (
                <div className="stats-bars">
                  {schedCatRows.map((row) => (
                    <div className="stats-bar-row" key={row.code}>
                      <div className="stats-bar-row__head">
                        <strong>{row.label}</strong>
                        <span>{row.count}건</span>
                      </div>
                      <div className="stats-track">
                        <div className="stats-fill" style={{ width: `${(row.count / maxSchedCat) * 100}%`, background: row.color }} />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>
        </>
      )}
    </div>
  );
}

export default function StatisticsPage() {
  const { tripId } = useParams();
  const { user } = useAuth();
  const permitted = user && /^[1-9][0-9]*$/.test(tripId);
  if (!permitted) {
    return <PageHeader title="이 여행 통계를 열 수 없습니다" action={<Button to={PATHS.trips}>내 여행으로</Button>} />;
  }
  return <TripStatisticsContent key={`${user?.user_id}:${tripId}`} tripId={tripId} />;
}
