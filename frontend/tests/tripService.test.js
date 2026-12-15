import test from 'node:test';
import assert from 'node:assert/strict';
import { createTripService } from '../src/services/tripService.js';

const trip = { trip_id: 12, trip_name: '도쿄 여행', settlement_currency: 'JPY' };

test('getMyTrips fetches /api/trips with cookie credentials and signal', async () => {
  const signal = new AbortController().signal;
  const service = createTripService(async (path, options) => {
    assert.equal(path, '/api/trips');
    assert.equal(options.credentials, 'include');
    assert.equal(options.signal, signal);
    return { trips: [trip] };
  });
  assert.deepEqual(await service.getMyTrips({ signal }), [trip]);
});

test('createTrip posts trimmed trip_name, uppercased currency and strips extra fields', async () => {
  const service = createTripService(async (path, options) => {
    assert.equal(path, '/api/trips');
    assert.equal(options.method, 'POST');
    assert.equal(options.credentials, 'include');
    assert.deepEqual(JSON.parse(options.body), {
      trip_name: '도쿄 여행',
      settlement_currency: 'JPY',
    });
    return { trip: { ...trip, extra_field: 'ignored' } };
  });
  assert.deepEqual(
    await service.createTrip({ trip_name: '  도쿄 여행  ', settlement_currency: 'jpy' }),
    trip,
  );
});

test('createTrip rejects malformed trip response payloads', async () => {
  for (const bad of [
    null,
    {},
    { trip: null },
    { trip: { trip_id: '12', trip_name: '도쿄 여행', settlement_currency: 'JPY' } },
    { trip: { trip_id: 0, trip_name: '도쿄 여행', settlement_currency: 'JPY' } },
    { trip: { trip_id: 12, trip_name: '   ', settlement_currency: 'JPY' } },
    { trip: { trip_id: 12, trip_name: '도쿄 여행', settlement_currency: 'KR' } },
  ]) {
    const service = createTripService(async () => bad);
    await assert.rejects(
      service.createTrip({ trip_name: '도쿄 여행', settlement_currency: 'JPY' }),
      /응답 형식/,
    );
  }
});

test('getDashboardSummary fetches /api/dashboard/summary with credentials and signal', async () => {
  const signal = new AbortController().signal;
  const service = createTripService(async (path, options) => {
    assert.equal(path, '/api/dashboard/summary');
    assert.equal(options.credentials, 'include');
    assert.equal(options.signal, signal);
    return { trip_count: 1 };
  });
  assert.deepEqual(await service.getDashboardSummary({ signal }), { trip_count: 1 });
});
