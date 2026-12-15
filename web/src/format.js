export const SEVERITY_ORDER = { high: 0, medium: 1, low: 2 };

export function describeAlert(a) {
  const d = a.details || {};
  switch (a.kind) {
    case "AIS_GAP":
      return `Transponder silent ${d.gap_minutes} min`;
    case "POSITION_JUMP":
      return `Jumped ${d.distance_nm} nm (${d.implied_knots} kn implied)`;
    case "ZONE_ENTRY":
      return `Entered ${d.zone}`;
    default:
      return a.kind;
  }
}

export function sortAlerts(alerts) {
  return [...alerts].sort(
    (x, y) => SEVERITY_ORDER[x.severity] - SEVERITY_ORDER[y.severity] || y.ts.localeCompare(x.ts),
  );
}

export function rejectRate(q) {
  return q && q.rows_in ? (100 * q.rows_rejected) / q.rows_in : 0;
}
