import { request } from './apiClient.js';

export function createExpenseBook(tripId, participants, settlementCurrency = 'KRW') {
  return request(`/api/trips/${encodeURIComponent(tripId)}/expense-book`, {
    method: 'POST',
    body: JSON.stringify({ participants, settlement_currency: settlementCurrency }),
  });
}

export function getExpenses(tripId) {
  return request(`/api/trips/${encodeURIComponent(tripId)}/expenses`);
}

export function addExpense(tripId, expense) {
  return request(`/api/trips/${encodeURIComponent(tripId)}/expenses`, {
    method: 'POST',
    body: JSON.stringify(expense),
  });
}
