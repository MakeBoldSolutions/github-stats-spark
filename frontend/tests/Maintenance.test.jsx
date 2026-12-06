import { describe, it, expect, afterEach, vi } from "vitest";
import { render, screen, cleanup, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import MaintenanceView from "../src/components/Maintenance/MaintenanceView";
import { visibleSections, sectionFromHash } from "../src/config/sections";
import {
  filterPullRequests,
  groupPullRequests,
  isPullRequestPayload,
  pullRequestExportRows,
  pullRequestTotals,
  scopePullRequestFile,
  sortPullRequests,
  updateSummary,
} from "../src/utils/pullRequests";

const pr = (repository, number, extra = {}) => ({
  repository,
  number,
  title: `Bump lib ${number}`,
  html_url: `https://github.com/${repository}/pull/${number}`,
  author: "dependabot",
  author_is_bot: true,
  state: "open",
  draft: false,
  mergeable: "mergeable",
  merge_state: "clean",
  auto_merge: false,
  labels: [],
  created_at: "2026-11-01T00:00:00Z",
  last_human_activity_at: null,
  check_state: "passing",
  required_state: "passing",
  checks: [],
  age_days: 35,
  days_since_human_activity: null,
  superseded_by: null,
  dependency: {
    ecosystem: "npm_and_yarn",
    group: null,
    update_size: "minor",
    packages: [{ package: "lib", from: "1.2.0", to: "1.3.0", size: "minor" }],
  },
  ...extra,
});

const FILE = {
  schema_version: 1,
  generated_at: "2026-12-06T12:00:00Z",
  closed_shown_days: 90,
  repositories: [
    {
      full_name: "o/a",
      html_url: "https://github.com/o/a",
      status: "available",
      reason: "none",
      required_checks: ["validate"],
      workflows: [
        {
          workflow: "CI",
          sha: "abc1234",
          conclusion: "success",
          status: "completed",
          run_at: "2026-12-05T00:00:00Z",
          html_url: "https://github.com/o/a/actions/runs/1",
        },
      ],
      workflows_status: "available",
      release: {
        tag: "v2.1.0",
        published_at: "2026-11-01T00:00:00Z",
        html_url: "https://github.com/o/a/releases/tag/v2.1.0",
      },
    },
    {
      full_name: "o/b",
      html_url: "https://github.com/o/b",
      status: "unavailable",
      reason: "rate_limited",
      last_success_at: "2026-12-05T00:00:00Z",
      required_checks: [],
      workflows: [],
      workflows_status: "unavailable",
      release: null,
    },
  ],
  pull_requests: [
    pr("o/a", 1, { age_days: 94 }),
    pr("o/a", 2, {
      check_state: "failing",
      required_state: "failing",
      mergeable: "conflicting",
      age_days: 3,
      dependency: {
        ecosystem: "pip",
        group: "pip-major",
        update_size: "major",
        packages: [
          { package: "x", from: "1", to: "2", size: "major" },
          { package: "y", from: "1", to: "2", size: "major" },
        ],
      },
    }),
    pr("o/b", 7, {
      author: "octo",
      author_is_bot: false,
      dependency: null,
      title: "Refresh the docs",
      age_days: 60,
      last_human_activity_at: "2026-12-01T00:00:00Z",
      days_since_human_activity: 5,
    }),
    pr("o/b", 4, {
      state: "merged",
      age_days: 20,
      superseded_by: null,
    }),
  ],
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("pull request helpers", () => {
  it("accepts only the worker's payload", () => {
    expect(isPullRequestPayload(FILE)).toBe(true);
    expect(isPullRequestPayload({ schema_version: 1 })).toBe(false);
  });

  it("filters by state, author, ecosystem, checks, conflicts and size", () => {
    const numbers = (filters) =>
      filterPullRequests(FILE.pull_requests, filters).map((p) => p.number);
    expect(numbers({ state: "open" })).toEqual([1, 2, 7]);
    expect(numbers({ state: "closed" })).toEqual([4]);
    expect(numbers({ author: "person" })).toEqual([7]);
    expect(numbers({ state: "open", ecosystem: "pip" })).toEqual([2]);
    expect(numbers({ ecosystem: "none" })).toEqual([7]);
    expect(numbers({ checks: "failing" })).toEqual([2]);
    expect(numbers({ conflicts: "yes" })).toEqual([2]);
    expect(numbers({ size: "major" })).toEqual([2]);
  });

  it("sorts and groups", () => {
    const open = filterPullRequests(FILE.pull_requests, { state: "open" });
    expect(sortPullRequests(open, "oldest").map((p) => p.number)).toEqual([
      1, 7, 2,
    ]);
    // Never touched by a person sorts first.
    expect(sortPullRequests(open, "idle").map((p) => p.number)).toEqual([
      1, 2, 7,
    ]);
    const groups = groupPullRequests(
      sortPullRequests(open, "oldest"),
      "author",
    );
    expect(groups.map(([label, items]) => [label, items.length])).toEqual([
      ["Bots", 2],
      ["People", 1],
    ]);
    expect(groupPullRequests(open, "")).toEqual([["", open]]);
  });

  it("counts, summarises updates and exports rows", () => {
    expect(pullRequestTotals(FILE.pull_requests)).toEqual({
      open: 3,
      dependabot: 2,
      failing: 1,
      conflicts: 1,
      idle: 2,
    });
    expect(updateSummary(FILE.pull_requests[0])).toBe("lib 1.2.0 → 1.3.0");
    expect(updateSummary(FILE.pull_requests[1])).toBe("2 packages");
    const [row] = pullRequestExportRows([FILE.pull_requests[1]]);
    expect(row).toMatchObject({
      repository: "o/a",
      number: 2,
      author_kind: "bot",
      ecosystem: "pip",
      group: "pip-major",
      update_size: "major",
    });
  });

  it("follows the scope", () => {
    const scoped = scopePullRequestFile(FILE, new Set(["o/b"]));
    expect(scoped.repositories.map((r) => r.full_name)).toEqual(["o/b"]);
    expect(scoped.pull_requests.map((p) => p.number)).toEqual([7, 4]);
    expect(scopePullRequestFile(FILE, null)).toBe(FILE);
  });
});

describe("the Maintenance section", () => {
  it("appears only when the evidence exists", () => {
    expect(visibleSections({}).map((s) => s.id)).not.toContain("maintenance");
    expect(visibleSections({ maintenance: true }).map((s) => s.id)).toContain(
      "maintenance",
    );
    expect(sectionFromHash("#maintenance")).toBe("maintenance");
  });

  it("shows open pull requests with links, checks and the repositories' state", () => {
    render(<MaintenanceView file={FILE} />);
    expect(
      screen.getByText("Open pull requests").nextSibling,
    ).toHaveTextContent("3");
    expect(screen.getByRole("link", { name: "o/a#1" })).toHaveAttribute(
      "href",
      "https://github.com/o/a/pull/1",
    );
    expect(
      screen.queryByRole("link", { name: "o/b#4" }),
    ).not.toBeInTheDocument();
    const list = screen.getByRole("table", { name: "Pull requests" });
    expect(within(list).getByText("Conflicts")).toBeInTheDocument();
    expect(within(list).getByText("Required failing")).toBeInTheDocument();

    const repos = screen.getByRole("table", { name: "Repositories" });
    expect(within(repos).getByText("Unavailable")).toBeInTheDocument();
    expect(
      within(repos).getByText(/GitHub rate limit; last read 2026-12-05/),
    ).toBeInTheDocument();
    expect(within(repos).getByText("v2.1.0")).toBeInTheDocument();
    expect(within(repos).getByText("CI")).toBeInTheDocument();
  });

  it("filters and groups the list", async () => {
    const user = userEvent.setup();
    render(<MaintenanceView file={FILE} />);
    await user.selectOptions(screen.getByLabelText("Author"), "person");
    expect(screen.getByRole("link", { name: "o/b#7" })).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "o/a#1" }),
    ).not.toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Author"), "");
    await user.selectOptions(screen.getByLabelText("Group by"), "repository");
    expect(
      screen.getByRole("heading", { name: "o/a (2)" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "o/b (1)" }),
    ).toBeInTheDocument();
  });

  it("offers a CSV export of what is shown", () => {
    render(<MaintenanceView file={FILE} />);
    expect(
      screen.getAllByRole("button", { name: /export/i }).length,
    ).toBeGreaterThan(0);
  });
});
