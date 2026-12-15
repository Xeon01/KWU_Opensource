import { request } from './apiClient.js';

export function createExpenseService(client = request) {
  return {
    createExpenseBook(tripId, participants, settlementCurrency = 'KRW') {
      return client(`/api/trips/${encodeURIComponent(tripId)}/expense-book`, {
        method: 'POST',
        credentials: 'include',
        body: JSON.stringify({ participants, settlement_currency: settlementCurrency }),
      });
    },

    getTripParticipants(tripId, { signal } = {}) {
      return client(`/api/trips/${encodeURIComponent(tripId)}/participants`, {
        credentials: 'include',
        signal,
      });
    },

    inviteTripParticipant(tripId, email) {
      return client(`/api/trips/${encodeURIComponent(tripId)}/participants`, {
        method: 'POST',
        credentials: 'include',
        body: JSON.stringify({ email: String(email ?? '').trim() }),
      });
    },

    getExpenses(tripId, { signal } = {}) {
      return client(`/api/trips/${encodeURIComponent(tripId)}/expenses`, {
        credentials: 'include',
        signal,
      });
    },

    addExpense(tripId, expense) {
      return client(`/api/trips/${encodeURIComponent(tripId)}/expenses`, {
        method: 'POST',
        credentials: 'include',
        body: JSON.stringify(expense),
      });
    },

    updateExpense(tripId, expenseId, expense) {
      return client(`/api/trips/${encodeURIComponent(tripId)}/expenses/${encodeURIComponent(expenseId)}`, {
        method: 'PUT',
        credentials: 'include',
        body: JSON.stringify(expense),
      });
    },

    deleteExpense(tripId, expenseId) {
      return client(`/api/trips/${encodeURIComponent(tripId)}/expenses/${encodeURIComponent(expenseId)}`, {
        method: 'DELETE',
        credentials: 'include',
      });
    },

    getSettlement(tripId, { signal } = {}) {
      return client(`/api/trips/${encodeURIComponent(tripId)}/settlement`, {
        credentials: 'include',
        signal,
      });
    },
  };
}

const defaultService = createExpenseService();

export const createExpenseBook = defaultService.createExpenseBook;
export const getTripParticipants = defaultService.getTripParticipants;
export const inviteTripParticipant = defaultService.inviteTripParticipant;
export const getExpenses = defaultService.getExpenses;
export const addExpense = defaultService.addExpense;
export const updateExpense = defaultService.updateExpense;
export const deleteExpense = defaultService.deleteExpense;
export const getSettlement = defaultService.getSettlement;
