import { describe, expect, it } from "vitest";
import { describeAlert, rejectRate, sortAlerts } from "./format.js";

describe("format", () => {
  it("describes each alert kind", () => {
    expect(describeAlert({ kind: "AIS_GAP", details: { gap_minutes: 126 } })).toBe("Transponder silent 126 min");
    expect(describeAlert({ kind: "ZONE_ENTRY", details: { zone: "CAPES" } })).toBe("Entered CAPES");
  });
  it("sorts high severity first, then newest", () => {
    const out = sortAlerts([
      { severity: "medium", ts: "2026-12-01T09:00" },
      { severity: "high", ts: "2026-12-01T07:00" },
      { severity: "high", ts: "2026-12-01T08:00" },
    ]);
    expect(out.map((a) => a.ts)).toEqual(["2026-12-01T08:00", "2026-12-01T07:00", "2026-12-01T09:00"]);
  });
  it("computes reject rate safely", () => {
    expect(rejectRate({ rows_in: 200, rows_rejected: 3 })).toBeCloseTo(1.5);
    expect(rejectRate(null)).toBe(0);
  });
});
