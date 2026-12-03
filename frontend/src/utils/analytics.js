export function formatAmount(value) {
  if (value == null) return '—';
  const [whole, fraction = ''] = value.split('.');
  const digits = fraction.replace(/0+$/, '').padEnd(2, '0');
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + '.' + digits;
}

// PostgreSQL NUMERIC(24,6). Only the chart width is rounded to a whole percentage.
export function barWidths(rows) {
  const values = rows.map(({ amount }) => {
    const [whole, fraction = ''] = amount.split('.');
    return BigInt(whole + fraction.padEnd(6, '0'));
  });
  const max = values.reduce((a, b) => a > b ? a : b, 0n);
  return values.map(n => max ? Number((100n * n + max / 2n) / max) : 0);
}

export function queryPath(endpoint, filters) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value !== '' && value != null) params.set(key, value);
  }
  return `/analytics/${endpoint}?${params}`;
}
