import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, ArrowLeftRight, CalendarDays, Search } from 'lucide-react';
import LocationPickerMap from '../../components/map/LocationPickerMap.jsx';
import TripRouteMap from '../../components/map/TripRouteMap.jsx';
import Button from '../../components/ui/Button.jsx';
import Card from '../../components/ui/Card.jsx';
import Input from '../../components/ui/Input.jsx';
import PageHeader from '../../components/ui/PageHeader.jsx';
import Select from '../../components/ui/Select.jsx';
import { useAuth } from '../../contexts/AuthContext.jsx';
import { DEMO_TRIP_ID, PATHS } from '../../routes/paths.js';
import { getCurrencies, getExchangeRate } from '../../services/currencyService.js';
import { getTripParticipants } from '../../services/expenseService.js';
import { getTripSchedules } from '../../services/scheduleService.js';
import { getWeatherByCoords, searchPlaces } from '../../services/weatherService.js';
import { SETTLEMENT_CURRENCY, currencySelectOptions } from '../../utils/currencyOptions.js';
import './places.css';

const PLACE_SEARCH_LANGS = [
  { value: 'auto', label: '언어: 자동' },
  { value: 'ko', label: '한국어' },
  { value: 'en', label: 'English' },
  { value: 'ja', label: '日本語' },
  { value: 'zh', label: '中文' },
  { value: 'fr', label: 'Français' },
  { value: 'es', label: 'Español' },
  { value: 'de', label: 'Deutsch' },
];

function PlacesContent({ tripId }) {
  const [tripMeta, setTripMeta] = useState({ tripName: '', settlementCurrency: SETTLEMENT_CURRENCY });
  const [schedules, setSchedules] = useState([]);

  const [query, setQuery] = useState('');
  const [searchLang, setSearchLang] = useState('auto');
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState('');
  const [results, setResults] = useState(null);
  const [pickedPlace, setPickedPlace] = useState(null);
  const [weatherState, setWeatherState] = useState({ status: 'idle', data: null });

  const [currencyStatus, setCurrencyStatus] = useState('loading');
  const [currencies, setCurrencies] = useState([]);
  const [fxAmount, setFxAmount] = useState('100');
  const [fxFrom, setFxFrom] = useState('USD');
  const [fxTo, setFxTo] = useState(SETTLEMENT_CURRENCY);
  const [fxDate, setFxDate] = useState('');
  const [fxLoading, setFxLoading] = useState(false);
  const [fxError, setFxError] = useState('');
  const [fxResult, setFxResult] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      getTripParticipants(tripId, { signal: controller.signal }),
      getTripSchedules(tripId, { signal: controller.signal }),
    ])
      .then(([partRes, schedRes]) => {
        if (controller.signal.aborted) return;
        const curr = partRes.settlement_currency || SETTLEMENT_CURRENCY;
        setTripMeta({ tripName: partRes.trip_name || tripId, settlementCurrency: curr });
        setFxTo(curr);
        setSchedules(schedRes);
      })
      .catch(() => {
        // Ignore load errors here; map and tools stay usable.
      });
    return () => controller.abort();
  }, [tripId]);

  useEffect(() => {
    const controller = new AbortController();
    setCurrencyStatus('loading');
    getCurrencies({ signal: controller.signal })
      .then((list) => {
        if (controller.signal.aborted) return;
        setCurrencies(list);
        setCurrencyStatus('ready');
      })
      .catch(() => {
        if (!controller.signal.aborted) setCurrencyStatus('error');
      });
    return () => controller.abort();
  }, []);

  async function selectLocation(place) {
    setPickedPlace(place);
    setWeatherState({ status: 'loading', data: null });
    try {
      const weather = await getWeatherByCoords(place.latitude, place.longitude);
      setWeatherState({ status: 'ready', data: weather });
    } catch {
      setWeatherState({ status: 'error', data: null });
    }
  }

  async function handleSearch(event) {
    event.preventDefault();
    const cleaned = query.trim();
    setSearchError('');
    if (!cleaned) {
      setSearchError('검색할 장소 이름을 입력해 주세요.');
      return;
    }
    setSearching(true);
    try {
      const list = await searchPlaces(cleaned, { lang: searchLang });
      setResults(list);
      if (list.length > 0) {
        selectLocation(list[0]);
      }
    } catch {
      setSearchError('장소를 검색하지 못했습니다. 잠시 후 다시 시도해 주세요.');
    } finally {
      setSearching(false);
    }
  }

  async function handleConvert(event) {
    event.preventDefault();
    setFxError('');
    const num = Number(fxAmount);
    if (!Number.isFinite(num) || num <= 0) {
      setFxError('0보다 큰 금액을 입력해 주세요.');
      return;
    }
    setFxLoading(true);
    try {
      const rateInfo = await getExchangeRate(fxFrom, fxTo, { date: fxDate || undefined });
      const rateNum = Number(rateInfo.rate);
      setFxResult({
        ...rateInfo,
        amount: num,
        converted: num * rateNum,
      });
    } catch {
      setFxError('환율 정보를 불러오지 못했습니다. 통화 코드나 날짜를 확인해 주세요.');
      setFxResult(null);
    } finally {
      setFxLoading(false);
    }
  }

  const fromOptions = currencySelectOptions(currencyStatus, currencies, fxFrom);
  const toOptions = currencySelectOptions(currencyStatus, currencies, fxTo);

  return (
    <div className="feature-page places-page">
      <Link to={PATHS.trips} className="feature-page__back"><ArrowLeft size={16} /> 내 여행으로 돌아가기</Link>
      <PageHeader
        eyebrow="PLACES · WEATHER · FX"
        title={tripMeta.tripName ? `${tripMeta.tripName} · 장소 / 지도` : '장소 / 지도'}
        description="전 세계 장소를 검색해 날씨를 미리 확인하고, 실시간·과거 환율도 바로 계산해 보세요."
        action={
          <Button to={PATHS.schedule(tripId)} icon={CalendarDays} variant="secondary">일정에 위치 추가하기</Button>
        }
      />

      <div className="places-top-grid">
        <Card as="section" className="places-card">
          <div className="places-card__head">
            <h2>장소 검색 및 날씨 미리보기</h2>
            <p>한국어·영어·일본어 등 외국어로 검색하거나 지도를 클릭해 날씨를 확인하세요.</p>
          </div>
          <form className="places-search-form" onSubmit={handleSearch}>
            <Input
              label="장소 / 도시 이름"
              name="place_query"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="예: 도쿄 디즈니랜드, Shibuya Sky, Paris"
            />
            <Select
              label="검색 언어"
              name="place_lang"
              value={searchLang}
              onChange={(e) => setSearchLang(e.target.value)}
              options={PLACE_SEARCH_LANGS}
            />
            <Button type="submit" icon={Search} disabled={searching}>
              {searching ? '검색 중…' : '검색'}
            </Button>
          </form>

          {searchError && <p role="alert">{searchError}</p>}

          {Array.isArray(results) && (
            results.length === 0 ? (
              <p>검색 결과가 없습니다. 다른 검색어나 언어로 시도해 보세요.</p>
            ) : (
              <ul className="places-results" aria-label="장소 검색 결과">
                {results.map((item, idx) => {
                  const active = pickedPlace?.latitude === item.latitude && pickedPlace?.longitude === item.longitude && pickedPlace?.name === item.name;
                  return (
                    <li key={`${item.latitude}-${item.longitude}-${idx}`} className={active ? 'places-results__active' : ''}>
                      <button type="button" onClick={() => selectLocation(item)}>
                        <strong>{item.name}</strong>
                        <small>{item.display_name}</small>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )
          )}

          <LocationPickerMap
            latitude={pickedPlace?.latitude ?? null}
            longitude={pickedPlace?.longitude ?? null}
            locationName={pickedPlace?.name ?? ''}
            onPick={({ latitude, longitude }) => selectLocation({
              name: `선택한 위치 (${latitude.toFixed(4)}, ${longitude.toFixed(4)})`,
              display_name: `${latitude.toFixed(4)}, ${longitude.toFixed(4)}`,
              latitude,
              longitude,
            })}
          />

          {pickedPlace && (
            <div className="places-weather-box">
              <div className="places-weather-box__head">
                <strong>{pickedPlace.name}</strong>
                <span>{pickedPlace.latitude.toFixed(4)}, {pickedPlace.longitude.toFixed(4)}</span>
              </div>
              {weatherState.status === 'loading' && <p role="status">날씨 정보를 불러오는 중입니다…</p>}
              {weatherState.status === 'error' && <p role="alert">날씨 정보를 불러오지 못했습니다.</p>}
              {weatherState.status === 'ready' && weatherState.data && (
                <>
                  <div>
                    <strong>
                      {weatherState.data.current.weather_icon} {weatherState.data.current.weather_desc}{' '}
                      {Math.round(weatherState.data.current.temperature)}°C
                    </strong>{' '}
                    <small>
                      체감 {Math.round(weatherState.data.current.apparent_temperature)}°C · 습도 {weatherState.data.current.relative_humidity}% · 풍속 {weatherState.data.current.wind_speed}km/h
                    </small>
                  </div>
                  {Array.isArray(weatherState.data.hourly) && weatherState.data.hourly.length > 0 && (
                    <div className="places-weather-hourly">
                      {weatherState.data.hourly.map((hour) => (
                        <div className="places-weather-hour" key={hour.datetime || hour.time}>
                          <strong>{hour.time}</strong>
                          <span aria-hidden="true">{hour.weather_icon}</span>
                          <strong>{hour.temperature != null ? `${Math.round(hour.temperature)}°C` : '-'}</strong>
                          <small>💧{hour.precipitation_probability ?? '-'}%</small>
                        </div>
                      ))}
                    </div>
                  )}
                </>
              )}
            </div>
          )}
        </Card>

        <Card as="section" className="places-card">
          <div className="places-card__head">
            <h2><ArrowLeftRight size={18} style={{ verticalAlign: 'text-bottom', marginRight: 6 }} />환율 계산기</h2>
            <p>Frankfurter API v2 기준 최신 또는 특정 날짜 환율을 계산합니다.</p>
          </div>
          <form className="places-fx-form" onSubmit={handleConvert}>
            <Input
              label="금액"
              name="fx_amount"
              type="number"
              min="0.0001"
              step="any"
              value={fxAmount}
              onChange={(e) => setFxAmount(e.target.value)}
              required
            />
            <div className="places-fx-form__row">
              <Select
                label="보유 통화"
                name="fx_from"
                value={fxFrom}
                onChange={(e) => setFxFrom(e.target.value)}
                options={fromOptions}
              />
              <Select
                label="변환 통화"
                name="fx_to"
                value={fxTo}
                onChange={(e) => setFxTo(e.target.value)}
                options={toOptions}
              />
            </div>
            <Input
              label="기준 날짜 (비우면 최신 환율)"
              name="fx_date"
              type="date"
              value={fxDate}
              onChange={(e) => setFxDate(e.target.value)}
            />
            <Button type="submit" disabled={fxLoading}>
              {fxLoading ? '계산 중…' : '환율 계산'}
            </Button>
          </form>
          {fxError && <p role="alert">{fxError}</p>}
          {fxResult && (
            <div className="places-fx-result">
              <small>{fxResult.amount.toLocaleString('ko-KR')} {fxResult.base} =</small>
              <strong>
                {fxResult.converted.toLocaleString('ko-KR', { maximumFractionDigits: 4 })} {fxResult.quote}
              </strong>
              <small>
                1 {fxResult.base} = {Number(fxResult.rate).toLocaleString('ko-KR', { maximumFractionDigits: 6 })} {fxResult.quote}
                {fxResult.date ? ` (${fxResult.date} 기준)` : ''}
              </small>
            </div>
          )}
        </Card>
      </div>

      <Card as="section" className="places-card">
        <div className="places-card__head">
          <h2>이 여행의 계획 핀 지도</h2>
          <p>일정 관리에서 등록한 위치 핀을 올리면 요약 날씨가, 클릭하면 아래에 시간대별 상세 날씨가 표시됩니다.</p>
        </div>
        <TripRouteMap schedules={schedules} tripName={tripMeta.tripName} />
      </Card>
    </div>
  );
}

export default function PlacesPage() {
  const { tripId } = useParams();
  const { user } = useAuth();
  const permitted = user ? /^[1-9][0-9]*$/.test(tripId) : tripId === DEMO_TRIP_ID;
  if (!permitted) {
    return <PageHeader title="이 여행 지도를 열 수 없습니다" action={<Button to={PATHS.trips}>내 여행으로</Button>} />;
  }
  return <PlacesContent key={`${user?.user_id ?? 'demo'}:${tripId}`} tripId={tripId} />;
}
