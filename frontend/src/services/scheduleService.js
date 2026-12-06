import { request } from './apiClient.js';

function schedulesPath(tripId) {
  return `/api/trips/${encodeURIComponent(tripId)}/schedules`;
}

export async function getScheduleCategories({ signal } = {}) {
  const { categories } = await request('/api/schedules/categories', { signal });
  return categories;
}

export function getScheduleCalendar(tripId, { year, month, signal }) {
  const query = new URLSearchParams({ year, month });
  return request(`${schedulesPath(tripId)}/calendar?${query}`, { credentials: 'include', signal });
}

export function saveSchedule(tripId, scheduleId, values) {
  const path = schedulesPath(tripId);
  return request(scheduleId == null ? path : `${path}/${encodeURIComponent(scheduleId)}`, {
    method: scheduleId == null ? 'POST' : 'PATCH',
    credentials: 'include',
    body: JSON.stringify(values),
  });
}

export function deleteSchedule(tripId, scheduleId) {
  return request(`${schedulesPath(tripId)}/${encodeURIComponent(scheduleId)}`, {
    method: 'DELETE',
    credentials: 'include',
  });
}
