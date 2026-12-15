import { useCallback, useEffect, useState } from "react";
import { describeAlert, rejectRate, sortAlerts } from "./format.js";

const KINDS = ["ALL", "ZONE_ENTRY", "POSITION_JUMP", "AIS_GAP"];

async function getJson(path) {
  const res = await fetch(path, { headers: { Accept: "application/json" } });
  if (!res.ok) throw new Error(`${path}: HTTP ${res.status}`);
  return res.json();
}

export default function App() {
  const [summary, setSummary] = useState({});
  const [alerts, setAlerts] = useState([]);
  const [quality, setQuality] = useState(null);
  const [kind, setKind] = useState("ALL");
  const [error, setError] = useState(null);

  const refresh = useCallback(async () => {
    try {
      const q = kind === "ALL" ? "" : `&kind=${kind}`;
      const [s, a, ql] = await Promise.all([
        getJson("/v1/alerts/summary"),
        getJson(`/v1/alerts?limit=200${q}`),
        getJson("/v1/quality/latest").catch(() => null),
      ]);
      setSummary(s);
      setAlerts(sortAlerts(a));
      setQuality(ql);
      setError(null);
    } catch (e) {
      setError(e.message);
    }
  }, [kind]);

  useEffect(() => {
    refresh();
    const id = setInterval(refresh, 30000);
    return () => clearInterval(id);
  }, [refresh]);

  return (
    <main>
      <header>
        <h1>Maritime Domain Awareness</h1>
        <button onClick={refresh}>Refresh</button>
      </header>
      {error && <p role="alert" className="error">Could not reach the API: {error}</p>}

      <section className="tiles" aria-label="Alert counts">
        {KINDS.slice(1).map((k) => (
          <div key={k} className="tile">
            <span className="label">{k.replace("_", " ")}</span>
            <span className="value">{summary[k] ?? 0}</span>
          </div>
        ))}
        <div className="tile">
          <span className="label">Last batch reject rate</span>
          <span className="value">{rejectRate(quality).toFixed(1)}%</span>
        </div>
      </section>

      <section>
        <label>
          Filter{" "}
          <select value={kind} onChange={(e) => setKind(e.target.value)}>
            {KINDS.map((k) => (
              <option key={k}>{k}</option>
            ))}
          </select>
        </label>
        <table>
          <caption className="sr-only">Alerts, high severity first</caption>
          <thead>
            <tr>
              <th scope="col">Severity</th>
              <th scope="col">Time (UTC)</th>
              <th scope="col">MMSI</th>
              <th scope="col">Alert</th>
              <th scope="col">Detail</th>
            </tr>
          </thead>
          <tbody>
            {alerts.map((a) => (
              <tr key={a.id}>
                <td><span className={`sev ${a.severity}`}>{a.severity}</span></td>
                <td>{a.ts.replace("T", " ").slice(0, 16)}</td>
                <td>{a.mmsi}</td>
                <td>{a.kind}</td>
                <td>{describeAlert(a)}</td>
              </tr>
            ))}
            {alerts.length === 0 && (
              <tr><td colSpan={5}>No alerts.</td></tr>
            )}
          </tbody>
        </table>
      </section>
    </main>
  );
}
