import test from 'node:test';
import assert from 'node:assert/strict';
import { createExpenseService } from '../src/services/expenseService.js';

test('participant endpoints include credentials and forward signal', async () => {
  const signal = new AbortController().signal;
  const calls = [];
  const service = createExpenseService(async (path, options) => {
    calls.push([path, options]);
    return { participants: [] };
  });

  await service.getTripParticipants(15, { signal });
  await service.inviteTripParticipant(15, ' friend@example.com ');

  assert.deepEqual(calls, [
    ['/api/trips/15/participants', { credentials: 'include', signal }],
    [
      '/api/trips/15/participants',
      {
        method: 'POST',
        credentials: 'include',
        body: JSON.stringify({ email: 'friend@example.com' }),
      },
    ],
  ]);
});

test('expense CRUD and settlement endpoints use expected paths and cookie credentials', async () => {
  const signal = new AbortController().signal;
  const calls = [];
  const service = createExpenseService(async (path, options) => {
    calls.push([path, options]);
    return { ok: true };
  });

  await service.getExpenses('15', { signal });
  await service.addExpense('15', { description: '숙박', original_amount: 100 });
  await service.updateExpense('15', 9, { description: '숙박 수정', original_amount: 120, paid_at: '2026-12-10' });
  await service.deleteExpense('15', 9);
  await service.getSettlement('15', { signal });

  assert.deepEqual(calls, [
    ['/api/trips/15/expenses', { credentials: 'include', signal }],
    [
      '/api/trips/15/expenses',
      {
        method: 'POST',
        credentials: 'include',
        body: JSON.stringify({ description: '숙박', original_amount: 100 }),
      },
    ],
    [
      '/api/trips/15/expenses/9',
      {
        method: 'PUT',
        credentials: 'include',
        body: JSON.stringify({ description: '숙박 수정', original_amount: 120, paid_at: '2026-12-10' }),
      },
    ],
    ['/api/trips/15/expenses/9', { method: 'DELETE', credentials: 'include' }],
    ['/api/trips/15/settlement', { credentials: 'include', signal }],
  ]);
});
