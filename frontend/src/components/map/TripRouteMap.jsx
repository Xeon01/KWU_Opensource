import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { X } from 'lucide-react';
import { getWeatherByCoords } from '../../services/weatherService.js';
import './map.css';

const DEFAULT_CENTER = [36.5, 127.8];
const DEFAULT_ZOOM = 7;

function createPinIcon(index, color, selected) {
  const safeColor = /^#[0-9A-Fa-f]{6}$/.test(String(color ?? '')) ? color : '#087f73';
  const badge = document.createElement('span');
  badge.className = `ntrip-pin-badge${selected ? ' ntrip-pin-badge--selected' : ''}`;
  badge.style.backgroundColor = safeColor;
  badge.textContent = String(index + 1);
  return L.divIcon({
    className: 'ntrip-pin-icon',
    html: badge,
    iconSize: [30, 30],
    iconAnchor: [15, 15],
  });
}

function formatScheduleTime(schedule) {
  const start = String(schedule.start_at ?? '').replace('T', ' ');
  if (!start) return '';
  return schedule.all_day ? `${start.slice(0, 10)} (종일)` : start.slice(0, 16);
}

function buildHoverTooltipDom(schedule, weatherState) {
  const card = document.createElement('div');
  card.className = 'ntrip-pin-card';

  const placeEl = document.createElement('strong');
  placeEl.className = 'ntrip-pin-card__place';
  placeEl.textContent = schedule.location_name || schedule.title;
  card.appendChild(placeEl);

  if (schedule.location_name && schedule.title && schedule.location_name !== schedule.title) {
    const titleEl = document.createElement('span');
    titleEl.className = 'ntrip-pin-card__title';
    titleEl.textContent = schedule.title;
    card.appendChild(titleEl);
  }

  const timeText = formatScheduleTime(schedule);
  if (timeText) {
    const timeEl = document.createElement('span');
    timeEl.className = 'ntrip-pin-card__time';
    timeEl.textContent = timeText;
    card.appendChild(timeEl);
  }

  const weatherBox = document.createElement('div');
  weatherBox.className = 'ntrip-pin-card__weather';

  if (!weatherState || weatherState.status === 'loading') {
    const statusEl = document.createElement('span');
    statusEl.className = 'ntrip-pin-card__status';
    statusEl.textContent = '날씨 불러오는 중…';
    weatherBox.appendChild(statusEl);
  } else if (weatherState.status === 'error') {
    const errEl = document.createElement('span');
    errEl.className = 'ntrip-pin-card__status ntrip-pin-card__status--error';
    errEl.textContent = '날씨 정보를 불러오지 못했습니다.';
    weatherBox.appendChild(errEl);
  } else {
    const { current, scheduled_day: scheduledDay } = weatherState.data;
    const mainRow = document.createElement('div');
    mainRow.className = 'ntrip-pin-card__weather-main';
    const temp = current?.temperature != null ? `${Math.round(current.temperature)}°C` : '-';
    mainRow.textContent = `${current?.weather_icon ?? '🌡️'} ${current?.weather_desc ?? '정보 없음'} · ${temp}`;
    weatherBox.appendChild(mainRow);

    const subParts = [];
    if (current?.apparent_temperature != null) {
      subParts.push(`체감 ${Math.round(current.apparent_temperature)}°C`);
    }
    if (current?.relative_humidity != null) {
      subParts.push(`습도 ${current.relative_humidity}%`);
    }
    if (subParts.length > 0) {
      const subRow = document.createElement('div');
      subRow.className = 'ntrip-pin-card__weather-sub';
      subRow.textContent = subParts.join(' · ');
      weatherBox.appendChild(subRow);
    }

    if (scheduledDay) {
      const forecastRow = document.createElement('div');
      forecastRow.className = 'ntrip-pin-card__forecast';
      const minT = scheduledDay.temp_min != null ? `${Math.round(scheduledDay.temp_min)}°C` : '-';
      const maxT = scheduledDay.temp_max != null ? `${Math.round(scheduledDay.temp_max)}°C` : '-';
      const prob = scheduledDay.precipitation_probability_max != null
        ? ` · 강수확률 ${scheduledDay.precipitation_probability_max}%`
        : '';
      forecastRow.textContent =
        `일정일(${scheduledDay.date}) 예보: ${scheduledDay.weather_icon ?? '🌡️'} ${scheduledDay.weather_desc ?? ''} ${minT}~${maxT}${prob}`;
      weatherBox.appendChild(forecastRow);
    }
  }

  const hintEl = document.createElement('div');
  hintEl.className = 'ntrip-pin-card__hint';
  hintEl.textContent = '클릭하면 아래에서 시간대별 상세 날씨 보기';
  weatherBox.appendChild(hintEl);

  card.appendChild(weatherBox);
  return card;
}

function WeatherDetailPanel({ schedule, weatherState, onClose }) {
  const weather = weatherState?.status === 'ready' ? weatherState.data : null;
  const current = weather?.current;
  const scheduledDay = weather?.scheduled_day;
  const hourly = Array.isArray(weather?.hourly) ? weather.hourly : [];
  const scheduleDate = String(schedule.start_at ?? '').slice(0, 10);
  const scheduleHour = !schedule.all_day ? String(schedule.start_at ?? '').slice(11, 13) : '';

  return (
    <section className="ntrip-weather-detail" aria-label="시간대별 상세 날씨">
      <div className="ntrip-weather-detail__header">
        <div>
          <h3>{schedule.location_name || schedule.title}</h3>
          <p className="ntrip-weather-detail__meta">
            {schedule.location_name && schedule.title !== schedule.location_name && (
              <span>{schedule.title} · </span>
            )}
            <span>{formatScheduleTime(schedule)}</span>
          </p>
        </div>
        <button
          type="button"
          className="ntrip-weather-detail__close"
          aria-label="상세 날씨 닫기"
          onClick={onClose}
        >
          <X size={18} aria-hidden="true" />
        </button>
      </div>

      {(!weatherState || weatherState.status === 'loading') && (
        <p className="ntrip-weather-detail__status" role="status">
          시간대별 상세 날씨를 불러오는 중입니다…
        </p>
      )}

      {weatherState?.status === 'error' && (
        <p className="ntrip-weather-detail__status ntrip-weather-detail__status--error" role="alert">
          날씨 정보를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.
        </p>
      )}

      {weather && (
        <>
          <div className="ntrip-weather-detail__summary">
            <div className="ntrip-weather-detail__current">
              <strong>
                {current?.weather_icon ?? '🌡️'} 현재 {current?.weather_desc ?? '정보 없음'}{' '}
                {current?.temperature != null ? `${Math.round(current.temperature)}°C` : '-'}
              </strong>
              <span>
                {current?.apparent_temperature != null && `체감 ${Math.round(current.apparent_temperature)}°C`}
                {current?.relative_humidity != null && ` · 습도 ${current.relative_humidity}%`}
                {current?.wind_speed != null && ` · 풍속 ${current.wind_speed}km/h`}
                {current?.precipitation != null && ` · 강수 ${current.precipitation}mm`}
              </span>
            </div>
            {scheduledDay && (
              <div className="ntrip-weather-detail__day-badge">
                일정일({scheduledDay.date}) {scheduledDay.weather_icon} {scheduledDay.weather_desc}{' '}
                {scheduledDay.temp_min != null ? `${Math.round(scheduledDay.temp_min)}°C` : '-'} ~{' '}
                {scheduledDay.temp_max != null ? `${Math.round(scheduledDay.temp_max)}°C` : '-'}
                {scheduledDay.precipitation_probability_max != null &&
                  ` · 강수확률 ${scheduledDay.precipitation_probability_max}%`}
              </div>
            )}
          </div>

          <div className="ntrip-weather-detail__hourly">
            <div className="ntrip-weather-detail__hourly-head">
              <h4>시간대별 상세 날씨 ({weather.hourly_date || '오늘'})</h4>
              {weather.hourly_is_fallback && weather.target_date && (
                <p className="ntrip-weather-detail__note">
                  일정일({weather.target_date})은 16일 예보 범위 밖이라 {weather.hourly_date} 기준 시간대별 날씨를 표시합니다.
                </p>
              )}
            </div>

            {hourly.length === 0 ? (
              <p className="ntrip-weather-detail__status">표시할 시간대별 날씨 데이터가 없습니다.</p>
            ) : (
              <div className="ntrip-hourly-grid">
                {hourly.map((entry) => {
                  const isScheduledHour =
                    Boolean(scheduleHour) &&
                    weather.hourly_date === scheduleDate &&
                    String(entry.time ?? '').slice(0, 2) === scheduleHour;
                  return (
                    <div
                      key={entry.datetime || entry.time}
                      className={`ntrip-hourly-card${isScheduledHour ? ' ntrip-hourly-card--highlight' : ''}`}
                    >
                      <div className="ntrip-hourly-card__top">
                        <strong>{entry.time}</strong>
                        {isScheduledHour && <span className="ntrip-hourly-card__tag">일정 시각</span>}
                      </div>
                      <div className="ntrip-hourly-card__main">
                        <span aria-hidden="true">{entry.weather_icon ?? '🌡️'}</span>
                        <strong>{entry.temperature != null ? `${Math.round(entry.temperature)}°C` : '-'}</strong>
                      </div>
                      <span className="ntrip-hourly-card__desc">{entry.weather_desc}</span>
                      <span className="ntrip-hourly-card__meta">
                        {entry.precipitation_probability != null ? `💧 ${entry.precipitation_probability}%` : '💧 -'}
                        {entry.wind_speed != null ? ` · 💨 ${Math.round(entry.wind_speed)}km/h` : ''}
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </>
      )}
    </section>
  );
}

export default function TripRouteMap({
  schedules = [],
  tripName = '',
  selectedScheduleId = null,
  onSelectSchedule,
}) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const layerGroupRef = useRef(null);
  const markersRef = useRef(new Map());
  const weatherCacheRef = useRef(new Map());
  const inFlightRef = useRef(new Map());
  const onSelectRef = useRef(onSelectSchedule);
  onSelectRef.current = onSelectSchedule;

  const [activeScheduleId, setActiveScheduleId] = useState(selectedScheduleId);
  const [, setWeatherVersion] = useState(0);

  useEffect(() => {
    setActiveScheduleId(selectedScheduleId);
  }, [selectedScheduleId]);

  const pinnedSchedules = useMemo(
    () => schedules.filter((item) => Number.isFinite(item.latitude) && Number.isFinite(item.longitude)),
    [schedules],
  );

  const weatherKeyFor = useCallback((schedule) => {
    const dateKey = String(schedule.start_at ?? '').slice(0, 10);
    return `${schedule.latitude.toFixed(3)},${schedule.longitude.toFixed(3)},${dateKey}`;
  }, []);

  const refreshTooltipContent = useCallback((schedule) => {
    const entry = markersRef.current.get(schedule.id);
    if (!entry) return;
    const key = weatherKeyFor(schedule);
    const state = weatherCacheRef.current.get(key) ?? { status: 'loading' };
    entry.marker.setTooltipContent(buildHoverTooltipDom(schedule, state));
  }, [weatherKeyFor]);

  const loadWeatherForSchedule = useCallback((schedule) => {
    const key = weatherKeyFor(schedule);
    const cached = weatherCacheRef.current.get(key);
    if (cached?.status === 'ready') {
      refreshTooltipContent(schedule);
      return;
    }

    if (!cached || cached.status === 'error') {
      weatherCacheRef.current.set(key, { status: 'loading' });
      setWeatherVersion((v) => v + 1);
    }
    refreshTooltipContent(schedule);

    if (inFlightRef.current.has(key)) {
      return;
    }

    const dateParam = /^\d{4}-\d{2}-\d{2}$/.test(String(schedule.start_at ?? '').slice(0, 10))
      ? String(schedule.start_at).slice(0, 10)
      : undefined;

    const promise = getWeatherByCoords(schedule.latitude, schedule.longitude, { date: dateParam })
      .then((data) => {
        weatherCacheRef.current.set(key, { status: 'ready', data });
      })
      .catch(() => {
        weatherCacheRef.current.set(key, { status: 'error' });
      })
      .finally(() => {
        inFlightRef.current.delete(key);
        setWeatherVersion((v) => v + 1);
        for (const item of pinnedSchedules) {
          if (weatherKeyFor(item) === key) {
            refreshTooltipContent(item);
          }
        }
      });

    inFlightRef.current.set(key, promise);
  }, [pinnedSchedules, refreshTooltipContent, weatherKeyFor]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container || mapRef.current) return undefined;

    const map = L.map(container, {
      center: DEFAULT_CENTER,
      zoom: DEFAULT_ZOOM,
    });

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 19,
    }).addTo(map);

    layerGroupRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
      layerGroupRef.current = null;
      markersRef.current.clear();
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    const layerGroup = layerGroupRef.current;
    if (!map || !layerGroup) return;

    layerGroup.clearLayers();
    markersRef.current.clear();

    if (pinnedSchedules.length === 0) {
      map.setView(DEFAULT_CENTER, DEFAULT_ZOOM);
      return;
    }

    const latlngs = pinnedSchedules.map((item) => [item.latitude, item.longitude]);
    if (latlngs.length >= 2) {
      L.polyline(latlngs, {
        color: '#087f73',
        weight: 3,
        opacity: 0.75,
        dashArray: '6 8',
      }).addTo(layerGroup);
    }

    pinnedSchedules.forEach((schedule, index) => {
      const key = weatherKeyFor(schedule);
      const state = weatherCacheRef.current.get(key) ?? { status: 'loading' };
      const marker = L.marker([schedule.latitude, schedule.longitude], {
        icon: createPinIcon(index, schedule.effective_color, schedule.id === activeScheduleId),
      });

      marker.bindTooltip(buildHoverTooltipDom(schedule, state), {
        direction: 'top',
        offset: [0, -14],
        opacity: 0.98,
        className: 'ntrip-pin-tooltip',
      });

      marker.on('mouseover', () => {
        loadWeatherForSchedule(schedule);
        marker.openTooltip();
      });

      marker.on('mouseout', () => {
        marker.closeTooltip();
      });

      marker.on('click', () => {
        marker.closeTooltip();
        loadWeatherForSchedule(schedule);
        setActiveScheduleId(schedule.id);
        onSelectRef.current?.(schedule.id);
      });

      marker.addTo(layerGroup);
      markersRef.current.set(schedule.id, { marker, schedule, index });
    });

    if (latlngs.length === 1) {
      map.setView(latlngs[0], 13);
    } else {
      map.fitBounds(L.latLngBounds(latlngs), { padding: [38, 38], maxZoom: 14 });
    }
  }, [pinnedSchedules, loadWeatherForSchedule, weatherKeyFor]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    markersRef.current.forEach(({ marker, schedule, index }) => {
      marker.setIcon(
        createPinIcon(index, schedule.effective_color, schedule.id === activeScheduleId),
      );
    });

    if (activeScheduleId == null) return;
    const target = markersRef.current.get(activeScheduleId);
    if (!target) return;

    map.panTo([target.schedule.latitude, target.schedule.longitude], { animate: true });
    loadWeatherForSchedule(target.schedule);
  }, [activeScheduleId, loadWeatherForSchedule]);

  const activeSchedule = useMemo(
    () => pinnedSchedules.find((item) => item.id === activeScheduleId) ?? null,
    [pinnedSchedules, activeScheduleId],
  );
  const activeWeatherState = activeSchedule
    ? weatherCacheRef.current.get(weatherKeyFor(activeSchedule)) ?? { status: 'loading' }
    : null;

  function closeDetail() {
    setActiveScheduleId(null);
    onSelectRef.current?.(null);
  }

  return (
    <div className="ntrip-route-map">
      <div className="ntrip-map-shell">
        <div
          ref={containerRef}
          className="ntrip-map-canvas ntrip-map-canvas--route"
          aria-label={`${tripName || '여행'} 경로 및 날씨 지도`}
        />
        {pinnedSchedules.length === 0 && (
          <div className="ntrip-map-empty-overlay">
            <p>아직 지도에 표시할 위치가 없습니다. 일정 관리에서 장소 검색이나 지도 클릭으로 위치를 추가해 보세요.</p>
          </div>
        )}
      </div>

      {activeSchedule && (
        <WeatherDetailPanel
          schedule={activeSchedule}
          weatherState={activeWeatherState}
          onClose={closeDetail}
        />
      )}
    </div>
  );
}
