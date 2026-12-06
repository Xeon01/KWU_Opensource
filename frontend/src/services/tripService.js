import { request } from './apiClient.js';

export async function getMyTrips({ signal } = {}) {
  const { trips } = await request('/api/trips', { credentials: 'include', signal });
  return trips;
}
