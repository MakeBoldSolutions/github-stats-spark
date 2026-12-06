import { describe, it, expect, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import SecurityView from "../src/components/Security/SecurityView";
import {
  aging,
  alertHistory,
  lifecycle,
  monthlyTrend,
  recentChange,
  recurringAlerts,
  remediation,
} from "../src/utils/alertHistory";
import { scopeAlertFile } from "../src/utils/storedAlerts";

vi.mock("../src/components/Security/AlertTrendChart", () => ({
  default: ({ trend }) => (
    <div data-testid="alert-trend-chart">{trend.length} months</div>
  ),
}));

const NOW = Date.parse("2026-03-15T00:00:00Z");

function alert(number, overrides = {}) {
  return {
    number,
    repository: "o/web",
    state: "open",
    severity: "high",
    package: `pkg${number}`,
    manifest_path: "package-lock.json",
    ghsa_id: `GHSA-${number}`,
    created_at: "2026-01-10T00:00:00Z",
    fixed_at: null,
    dismissed_at: null,
    reopened_at: [],
    age_days: 0,
    ...overrides,
  };
}

describe("alert lifecycle", () => {
  it("is new while open and recent, then resolved with its turnaround", () => {
    const opened = alert(1, { created_at: "2026-03-01T00:00:00Z" });
    expect(recentChange(opened, NOW)).toBe("new");

    const fixed = {
      ...opened,
      state: "fixed",
      fixed_at: "2026-03-11T00:00:00Z",
    };
    expect(recentChange(fixed, NOW)).toBe("resolved");
    expect(remediation([fixed])).toEqual({
      count: 1,
      medianDays: 10,
      p90Days: 10,
    });
  });

  it("is neither new nor resolved outside the window", () => {
    expect(recentChange(alert(1), NOW)).toBeNull();
    const old = alert(2, { state: "fixed", fixed_at: "2026-01-20T00:00:00Z" });
    expect(recentChange(old, NOW)).toBeNull();
  });

  it("counts only fixed alerts as remediated, with median and 90th percentile", () => {
    const fixedAfter = (n, days) =>
      alert(n, {
        state: "fixed",
        created_at: "2026-01-01T00:00:00Z",
        fixed_at: new Date(
          Date.parse("2026-01-01T00:00:00Z") + days * 86400000,
        ).toISOString(),
      });
    const alerts = [
      ...[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((d) => fixedAfter(d, d)),
      alert(11, { state: "dismissed", dismissed_at: "2026-01-02T00:00:00Z" }),
      alert(12),
    ];
    expect(remediation(alerts)).toEqual({
      count: 10,
      medianDays: 5.5,
      p90Days: 9,
    });
    expect(remediation([alert(1)])).toEqual({
      count: 0,
      medianDays: null,
      p90Days: null,
    });
  });

  it("treats a reopened alert and a repeat of a closed advisory as recurring", () => {
    const reopened = alert(1, { reopened_at: ["2026-03-01T00:00:00Z"] });
    const first = alert(2, {
      ghsa_id: "GHSA-x",
      package: "lodash",
      state: "fixed",
      fixed_at: "2026-01-15T00:00:00Z",
    });
    const repeat = alert(3, {
      ghsa_id: "GHSA-x",
      package: "lodash",
      created_at: "2026-02-01T00:00:00Z",
    });
    const elsewhere = alert(4, {
      repository: "o/api",
      ghsa_id: "GHSA-x",
      package: "lodash",
      created_at: "2026-02-01T00:00:00Z",
    });
    expect(recurringAlerts([reopened, first, repeat, elsewhere])).toEqual(
      new Set(["o/web#1", "o/web#3"]),
    );
  });

  it("ignores alerts without a creation date instead of inventing one", () => {
    const undated = alert(1, { created_at: null });
    expect(lifecycle(undated).opened).toBeNull();
    expect(
      monthlyTrend([undated], NOW, 3).every((m) => m.openTotal === 0),
    ).toBe(true);
    expect(aging([undated], NOW)).toEqual({
      under30: 0,
      under90: 0,
      under365: 0,
      older: 0,
    });
  });
});

describe("monthly trend", () => {
  it("counts opened, resolved and open-at-month-end per UTC month", () => {
    const alerts = [
      alert(1, { created_at: "2026-01-10T00:00:00Z" }),
      alert(2, {
        created_at: "2026-01-20T00:00:00Z",
        state: "fixed",
        fixed_at: "2026-02-05T00:00:00Z",
        severity: "critical",
      }),
      alert(3, {
        created_at: "2026-03-01T00:00:00Z",
        state: "dismissed",
        dismissed_at: "2026-03-02T00:00:00Z",
      }),
    ];
    const trend = monthlyTrend(alerts, NOW, 3);
    expect(trend.map((m) => m.month)).toEqual([
      "2026-01",
      "2026-02",
      "2026-03",
    ]);
    expect(trend.map((m) => [m.opened, m.resolved, m.openTotal])).toEqual([
      [2, 0, 2],
      [0, 1, 1],
      [1, 1, 1],
    ]);
    expect(trend[0].open.critical).toBe(1);
  });

  it("buckets open alerts by age", () => {
    const alerts = [
      alert(1, { created_at: "2026-03-10T00:00:00Z" }),
      alert(2, { created_at: "2026-01-10T00:00:00Z" }),
      alert(3, { created_at: "2025-06-01T00:00:00Z" }),
      alert(4, { created_at: "2024-01-01T00:00:00Z" }),
      alert(5, { created_at: "2024-01-01T00:00:00Z", state: "fixed" }),
    ];
    expect(aging(alerts, NOW)).toEqual({
      under30: 1,
      under90: 1,
      under365: 1,
      older: 1,
    });
  });

  it("gives the same result for the same alerts and clock", () => {
    const file = {
      repositories: [
        { full_name: "o/web", last_success_at: "2026-03-14T00:00:00Z" },
      ],
      alerts: [
        alert(1),
        alert(2, { state: "fixed", fixed_at: "2026-02-01T00:00:00Z" }),
      ],
    };
    const strip = ({ changeOf, ...rest }) => rest;
    expect(strip(alertHistory(file, NOW))).toEqual(
      strip(alertHistory(file, NOW)),
    );
  });
});

function makeFile() {
  return {
    schema_version: 1,
    generated_at: "2026-03-15T00:00:00Z",
    repositories: [
      {
        full_name: "o/web",
        client: null,
        status: "available",
        reason: "none",
        last_success_at: "2026-03-14T06:00:00Z",
        counts: {
          open: { total: 2, critical: 0, high: 2, medium: 0, low: 0 },
          dismissed: 0,
          fixed: 1,
        },
      },
    ],
    alerts: [
      alert(1, { created_at: "2026-03-10T00:00:00Z" }),
      alert(2, { reopened_at: ["2026-03-01T00:00:00Z"] }),
      alert(3, {
        state: "fixed",
        created_at: "2026-02-20T00:00:00Z",
        fixed_at: "2026-03-02T00:00:00Z",
      }),
    ],
    untracked: { alerts: 4, open: 1 },
  };
}

describe("Security history panel", () => {
  it("shows new, resolved, time to fix, recurring and freshness", () => {
    render(<SecurityView file={makeFile()} />);
    const panel = screen.getByRole("region", { name: "History" });
    const tile = (label) =>
      within(panel).getByText(label).parentElement.querySelector("strong")
        .textContent;
    expect(tile("New (30 days)")).toBe("1");
    expect(tile("Resolved (30 days)")).toBe("1");
    expect(tile("Median time to fix")).toBe("10 days");
    expect(tile("Recurring")).toBe("1");
    expect(panel).toHaveTextContent("alerts last read 2026-03-14");
    expect(panel).toHaveTextContent(
      "4 stored alerts belong to repositories no source collects any more (1 open)",
    );
    expect(within(panel).getByTestId("alert-trend-chart")).toHaveTextContent(
      "12 months",
    );
    expect(
      within(panel).getByRole("table", { name: "Alerts by month" }),
    ).toBeInTheDocument();
  });

  it("marks alerts in the list as new or recurring", () => {
    render(<SecurityView file={makeFile()} />);
    const table = screen.getByRole("table", { name: "Alerts" });
    expect(within(table).getByText("New")).toBeInTheDocument();
    expect(within(table).getByText("Recurring")).toBeInTheDocument();
  });

  it("leaves uncollected repositories out of a narrower scope", () => {
    const scoped = scopeAlertFile(makeFile(), new Set(["o/web"]));
    render(<SecurityView file={scoped} />);
    expect(
      screen.getByRole("region", { name: "History" }),
    ).not.toHaveTextContent("no source collects");
  });
});
