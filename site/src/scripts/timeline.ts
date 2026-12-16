// Members by year, from the joining and leaving dates of a roster (SPEC §6.5 item 6, §8 V3): the
// same counting for the "Membership over time" chart on intblock cards (at build time) and for the
// accession timeline explorer (in the browser). No imports, so the explorer's bundle stays small.

export interface Dated {
  joined: string | null;
  left: string | null;
  // Earlier periods of a re-admitted member (contract 5.4), oldest first.
  prior_periods?: { joined: string | null; left: string | null }[];
}

// A period of membership in whole years. A member in year y if from <= y and it had not left by y:
// a country that left in y is no longer counted in y.
export interface Span {
  from: number;
  to: number | null;
}

export const yearOf = (d: string | null | undefined): number | null => (d && /^\d{4}/.test(d) ? Number(d.slice(0, 4)) : null);

// The periods of one roster row, earlier periods first, or null when its current period has no
// joining year (such rows are not counted, as before contract 5.4). An earlier period without a
// joining year is left out; one without a leaving year ends when the next period begins.
export function spans(r: Dated): Span[] | null {
  if (yearOf(r.joined) === null) return null;
  const periods = [...(r.prior_periods ?? []), { joined: r.joined, left: r.left }];
  const out: Span[] = [];
  periods.forEach((p, i) => {
    const from = yearOf(p.joined);
    if (from === null) return;
    const last = i === periods.length - 1;
    out.push({ from, to: yearOf(p.left) ?? (last ? null : yearOf(periods[i + 1].joined) ?? yearOf(r.joined)) });
  });
  return out;
}

// The period that covers year y, if any.
export const periodIn = (s: Span[], y: number): Span | undefined => s.find((p) => p.from <= y && (p.to === null || p.to > y));

// Members in each year from the first joining year to `last`; each row counts once a year.
export function membersByYear(rows: Span[][], last: number): { year: number; value: number }[] {
  if (!rows.length) return [];
  const series: { year: number; value: number }[] = [];
  for (let y = Math.min(...rows.flatMap((s) => s.map((p) => p.from))); y <= last; y++) {
    series.push({ year: y, value: rows.filter((s) => periodIn(s, y)).length });
  }
  return series;
}
