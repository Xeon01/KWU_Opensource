import { useEffect, useRef } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import './map.css';

const DEFAULT_CENTER = [36.5, 127.8];
const DEFAULT_ZOOM = 7;

function createPickerIcon() {
  return L.divIcon({
    className: 'ntrip-pin-icon',
    html: '<span class="ntrip-pin-badge ntrip-pin-badge--selected" style="background:#087f73">📍</span>',
    iconSize: [30, 30],
    iconAnchor: [15, 15],
  });
}

export default function LocationPickerMap({
  latitude,
  longitude,
  locationName,
  onPick,
  disabled = false,
}) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const markerRef = useRef(null);
  const onPickRef = useRef(onPick);
  const disabledRef = useRef(disabled);

  onPickRef.current = onPick;
  disabledRef.current = disabled;

  useEffect(() => {
    const container = containerRef.current;
    if (!container || mapRef.current) return undefined;

    const hasCoords = Number.isFinite(latitude) && Number.isFinite(longitude);
    const map = L.map(container, {
      center: hasCoords ? [latitude, longitude] : DEFAULT_CENTER,
      zoom: hasCoords ? 14 : DEFAULT_ZOOM,
    });

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 19,
    }).addTo(map);

    map.on('click', (event) => {
      if (disabledRef.current) return;
      onPickRef.current?.({
        latitude: Number(event.latlng.lat.toFixed(6)),
        longitude: Number(event.latlng.lng.toFixed(6)),
      });
    });

    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
      markerRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    const hasCoords = Number.isFinite(latitude) && Number.isFinite(longitude);
    if (!hasCoords) {
      if (markerRef.current) {
        markerRef.current.remove();
        markerRef.current = null;
      }
      return;
    }

    const latlng = [latitude, longitude];
    if (!markerRef.current) {
      markerRef.current = L.marker(latlng, { icon: createPickerIcon() }).addTo(map);
    } else {
      markerRef.current.setLatLng(latlng);
    }

    if (locationName) {
      markerRef.current.bindTooltip(locationName, { direction: 'top' });
    } else {
      markerRef.current.unbindTooltip();
    }

    const targetZoom = Math.max(map.getZoom(), 13);
    map.setView(latlng, targetZoom, { animate: true });
  }, [latitude, longitude, locationName]);

  return (
    <div className="ntrip-map-shell">
      <div
        ref={containerRef}
        className={`ntrip-map-canvas ntrip-map-canvas--picker${disabled ? ' ntrip-map-canvas--disabled' : ''}`}
        aria-label="일정 위치 선택 지도"
      />
    </div>
  );
}
