import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, cleanup, within } from "@testing-library/react";
import RepositoryDetail from "../src/components/DrillDown/RepositoryDetail";
import {
  ageLabel,
  figuresReused,
  freshnessRows,
} from "../src/utils/dataFreshness";

const NOW = new Date("2026-12-07T12:00:00Z");

const repository = {
  name: "Texecon",
  url: "https://github.com/markhazleton/Texecon",
  language: "HTML",
  pushed_at: "2026-12-04T09:00:00Z",
  figures_fetched_at: "2026-12-04T10:00:00Z",
  attention_metrics: {},
  pull_request_summary: {},
  security_summary: {},
  diagnostics_summary: {},
};

describe("data age", () => {
  afterEach(cleanup);

  it("labels ages and never invents one", () => {
    expect(ageLabel("2026-12-07T11:59:30Z", NOW)).toBe("just now");
    expect(ageLabel("2026-12-07T11:48:00Z", NOW)).toBe("12 min ago");
    expect(ageLabel("2026-12-07T07:00:00Z", NOW)).toBe("5 h ago");
    expect(ageLabel("2026-12-06T11:00:00Z", NOW)).toBe("1 day ago");
    expect(ageLabel("2026-12-04T10:00:00Z", NOW)).toBe("3 days ago");
    expect(ageLabel(null, NOW)).toBeNull();
    expect(ageLabel("not a date", NOW)).toBeNull();
  });

  it("says when a collection re-used an earlier reading", () => {
    expect(figuresReused(repository, "2026-12-07T11:00:00Z")).toBe(true);
    expect(
      figuresReused(
        { figures_fetched_at: "2026-12-07T10:59:00Z" },
        "2026-12-07T11:00:00Z",
      ),
    ).toBe(false);
    expect(figuresReused({}, "2026-12-07T11:00:00Z")).toBe(false);
  });

  it("lists security and pull request checks only where they are loaded", () => {
    const publicRows = freshnessRows(
      { repository, collectedAt: "2026-12-07T11:00:00Z" },
      NOW,
    );
    expect(publicRows.map((r) => r.key)).toEqual([
      "figures",
      "collected",
      "pushed",
    ]);
    expect(publicRows[0].age).toBe("3 days ago");

    const rows = freshnessRows(
      {
        repository: { ...repository, figures_fetched_at: undefined },
        collectedAt: "2026-12-07T11:00:00Z",
        security: { coverage: { checked_at: "2026-12-07T09:50:00Z" } },
        pullRequests: { checked_at: null },
      },
      NOW,
    );
    expect(rows.map((r) => [r.key, r.age])).toEqual([
      ["figures", null],
      ["collected", "1 h ago"],
      ["pushed", "3 days ago"],
      ["security", "2 h ago"],
      ["pullRequests", null],
    ]);
    expect(rows[0].missing).toMatch(/not recorded/);
  });

  it("shows each age in the drawer, with the reason when figures were re-used", () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(NOW);
    try {
      render(
        <RepositoryDetail
          repository={repository}
          onClose={vi.fn()}
          collectedAt="2026-12-07T11:00:00Z"
          security={{
            coverage: { checked_at: "2026-12-07T09:50:00Z", status: "ok" },
            alerts: [],
          }}
          pullRequests={{ checked_at: "2026-12-07T11:04:00Z" }}
        />,
      );
    } finally {
      vi.useRealTimers();
    }
    const age = within(screen.getByRole("region", { name: "Data age" }));
    const value = (label) =>
      age.getByText(label).closest("div").querySelector("dd").textContent;
    expect(value("Scores and counts read from GitHub")).toMatch(/^3 days ago/);
    expect(value("Last collection")).toMatch(/^1 h ago/);
    expect(value("Security alerts checked")).toMatch(/^2 h ago/);
    expect(value("Pull requests checked")).toMatch(/^56 min ago/);
    expect(age.getByText(/re-used that reading/)).toBeInTheDocument();
    expect(
      age.getByText(/security alerts and pull requests are checked/),
    ).toBeInTheDocument();
  });

  it("flags security and pull request checks made before the last push", () => {
    const rows = freshnessRows(
      {
        repository: { ...repository, pushed_at: "2026-12-07T15:07:00Z" },
        collectedAt: "2026-12-07T15:30:00Z",
        security: { coverage: { checked_at: "2026-12-07T15:02:00Z" } },
        pullRequests: { checked_at: "2026-12-07T15:34:00Z" },
      },
      NOW,
    );
    expect(rows.filter((r) => r.beforePush).map((r) => r.key)).toEqual([
      "security",
    ]);

    render(
      <RepositoryDetail
        repository={{ ...repository, pushed_at: "2026-12-07T15:07:00Z" }}
        onClose={vi.fn()}
        collectedAt="2026-12-07T15:30:00Z"
        security={{
          coverage: { checked_at: "2026-12-07T15:02:00Z", status: "ok" },
          alerts: [],
        }}
        pullRequests={{ checked_at: "2026-12-07T15:34:00Z" }}
      />,
    );
    const age = within(screen.getByRole("region", { name: "Data age" }));
    expect(age.getAllByText("before the last push")).toHaveLength(1);
    expect(age.getByText(/may not show yet/)).toBeInTheDocument();
  });

  it("does not hide a missing reading time on the public site", () => {
    render(
      <RepositoryDetail
        repository={{ ...repository, figures_fetched_at: undefined }}
        onClose={vi.fn()}
        collectedAt="2026-12-07T11:00:00Z"
      />,
    );
    const age = within(screen.getByRole("region", { name: "Data age" }));
    expect(age.getByText(/not recorded/)).toBeInTheDocument();
    expect(age.queryByText("Security alerts checked")).not.toBeInTheDocument();
    expect(age.queryByText(/re-used that reading/)).not.toBeInTheDocument();
  });
});
