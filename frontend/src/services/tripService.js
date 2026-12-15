import { request } from './apiClient.js';

function validateTrip(value) {
  if (
    !value ||
    typeof value !== 'object' ||
    !Number.isInteger(value.trip_id) ||
    value.trip_id <= 0 ||
    typeof value.trip_name !== 'string' ||
    !value.trip_name.trim() ||
    typeof value.settlement_currency !== 'string' ||
    !/^[A-Za-z]{3}$/.test(value.settlement_currency.trim())
  ) {
    throw new Error('여행 응답 형식이 올바르지 않습니다.');
  }
  return {
    trip_id: value.trip_id,
    trip_name: value.trip_name,
    ...(value.owner_id != null ? { owner_id: value.owner_id } : {}),
    settlement_currency: value.settlement_currency.trim().toUpperCase(),
  };
}

export function createTripService(client = request) {
  return {
    async getMyTrips({ signal } = {}) {
      const data = await client('/api/trips', { credentials: 'include', signal });
      if (!Array.isArray(data?.trips)) {
        throw new Error('여행 응답 형식이 올바르지 않습니다.');
      }
      return data.trips;
    },

    async createTrip({ trip_name, settlement_currency = 'KRW' }) {
      const data = await client('/api/trips', {
        method: 'POST',
        credentials: 'include',
        body: JSON.stringify({
          trip_name: String(trip_name ?? '').trim(),
          settlement_currency: String(settlement_currency ?? 'KRW').trim().toUpperCase(),
        }),
      });
      return validateTrip(data?.trip);
    },

    async getDashboardSummary({ signal } = {}) {
      return client('/api/dashboard/summary', { credentials: 'include', signal });
    },
  };
}

const defaultService = createTripService();

export const getMyTrips = defaultService.getMyTrips;
export const createTrip = defaultService.createTrip;
export const getDashboardSummary = defaultService.getDashboardSummary;

export const deleteTrip = tripId => request(`/api/trips/${encodeURIComponent(tripId)}`, { method: 'DELETE', credentials: 'include' });
export const getInvitations = ({signal} = {}) => request('/api/invitations', { credentials: 'include', signal });
export const respondInvitation = (tripId, accept) => request(`/api/invitations/${encodeURIComponent(tripId)}/respond`, {method:'POST', credentials:'include', body: JSON.stringify({accept})});
export const kickParticipant = (tripId, userId) => request(`/api/trips/${encodeURIComponent(tripId)}/participants/${encodeURIComponent(userId)}`, {method:'DELETE', credentials:'include'});
