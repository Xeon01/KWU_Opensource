export const EXPENSE_CATEGORIES = [
  { value: 'food', label: '식비' },
  { value: 'transport', label: '교통비' },
  { value: 'lodging', label: '숙박비' },
  { value: 'shopping', label: '쇼핑' },
  { value: 'sightseeing', label: '관광비' },
  { value: 'other', label: '기타' },
];

export function expenseCategoryLabel(code) {
  return EXPENSE_CATEGORIES.find(category => category.value === code)?.label || '기타';
}

export function summarizeExpenseCategories(expenses) {
  const totals = new Map();
  for (const item of expenses) {
    const label = expenseCategoryLabel(item.category);
    totals.set(label, (totals.get(label) || 0) + (Number(item.amount) || 0));
  }
  return [...totals.entries()].sort((a, b) => b[1] - a[1]);
}
