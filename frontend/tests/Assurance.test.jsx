import { describe, it, expect, afterEach, vi } from "vitest";
import { render, screen, cleanup, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AssuranceView from "../src/components/Maintenance/AssuranceView";
import BaselineEditor, {
  formatJobKinds,
  parseJobKinds,
} from "../src/components/Admin/BaselineEditor";
import {
  assuranceExportRows,
  assuranceTotals,
  filterAssurance,
  isAssurancePayload,
  scopeAssuranceFile,
} from "../src/utils/assurance";

const scan = {
  name: "GitGuardian Security Checks",
  result: "success",
  kinds: ["security"],
  basis: "job name rule: security ('gitguardian')",
  url: "https://github.com/check/1",
};

const row = (full_name, extra = {}) => ({
  full_name,
  html_url: `https://github.com/${full_name}`,
  read_status: "available",
  read_reason: "none",
  baseline: {
    kind: null,
    core_function: "",
    validation_approach: "",
    not_applicable: false,
    job_kinds: {},
  },
  tests_pull_requests: {
    state: "passed",
    detail: "3 of 3 recent pull requests ran tests",
  },
  tests_default_branch: {
    state: "passed",
    age_days: 2,
    detail: "checks on the head commit",
  },
  build_default_branch: { state: "passed" },
  auto_merge: {
    state: "met",
    missing: [],
    required: [{ name: "validate", kinds: ["build", "test"] }],
  },
  ...extra,
});

const FILE = {
  schema_version: 1,
  stale_days: 30,
  repositories: [
    row("o/tested", {
      baseline: {
        kind: "library",
        core_function: "Parses feeds",
        validation_approach: "",
        not_applicable: false,
        job_kinds: { validate: ["build", "test"] },
      },
    }),
    row("o/scan-only", {
      tests_pull_requests: {
        state: "missing",
        detail:
          "no test check; ran: security (0 of 4 recent pull requests ran tests)",
        checks: [scan],
        pull_request: {
          number: 9,
          url: "https://github.com/o/scan-only/pull/9",
        },
      },
      tests_default_branch: {
        state: "missing",
        detail: "no CI on the default branch",
      },
      build_default_branch: { state: "missing" },
      auto_merge: {
        state: "gap",
        missing: ["build", "test"],
        required: [
          { name: "GitGuardian Security Checks", kinds: ["security"] },
        ],
      },
    }),
    row("o/old", {
      tests_default_branch: {
        state: "stale",
        last_result: "passed",
        age_days: 40,
      },
      auto_merge: { state: "not_applicable", missing: [], required: [] },
    }),
  ],
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("functional assurance helpers", () => {
  it("accepts only the worker's payload and follows the scope", () => {
    expect(isAssurancePayload(FILE)).toBe(true);
    expect(isAssurancePayload({ schema_version: 2, repositories: [] })).toBe(
      false,
    );
    const scoped = scopeAssuranceFile(FILE, new Set(["o/old"]));
    expect(scoped.repositories.map((r) => r.full_name)).toEqual(["o/old"]);
  });

  it("filters, counts and exports", () => {
    expect(
      filterAssurance(FILE.repositories, { state: "missing" }).map(
        (r) => r.full_name,
      ),
    ).toEqual(["o/scan-only"]);
    expect(
      filterAssurance(FILE.repositories, {
        side: "tests_default_branch",
        state: "stale",
      }).map((r) => r.full_name),
    ).toEqual(["o/old"]);
    expect(filterAssurance(FILE.repositories, { gate: "gap" })).toHaveLength(1);
    expect(assuranceTotals(FILE.repositories)).toMatchObject({
      prTestsPassed: 2,
      defaultTestsPassed: 1,
      noTests: 1,
      gateGaps: 1,
      baselines: 1,
    });
    const [first] = assuranceExportRows(FILE.repositories);
    expect(first).toMatchObject({
      repository: "o/tested",
      kind: "library",
      gate: "met",
      required_checks: "validate",
    });
  });

  it("reads and writes declared job kinds one per line", () => {
    expect(
      parseJobKinds(
        "validate: build, Test\n\nbad line\npython-tests (x): test",
      ),
    ).toEqual({
      validate: ["build", "test"],
      "python-tests (x)": ["test"],
    });
    expect(formatJobKinds({ validate: ["build", "test"] })).toBe(
      "validate: build, test",
    );
  });
});

describe("the functional assurance table", () => {
  it("never shows a secret scan as tests passed and explains why", () => {
    render(<AssuranceView file={FILE} />);
    const table = screen.getByRole("table", { name: "Functional assurance" });
    const scanRow = within(table)
      .getByRole("link", { name: "o/scan-only" })
      .closest("tr");
    expect(within(scanRow).getAllByText("Missing").length).toBeGreaterThan(0);
    expect(within(scanRow).queryByText("Passed")).not.toBeInTheDocument();
    expect(within(scanRow).getByText(/ran: security/)).toBeInTheDocument();
    expect(
      within(scanRow).getByText(/Required checks lack: build and test/),
    ).toBeInTheDocument();
    expect(
      within(scanRow).getByText(/job name rule: security/),
    ).toBeInTheDocument();

    const oldRow = within(table)
      .getByRole("link", { name: "o/old" })
      .closest("tr");
    expect(within(oldRow).getByText("Stale")).toBeInTheDocument();
    expect(within(oldRow).getByText("last passed")).toBeInTheDocument();

    const tested = within(table)
      .getByRole("link", { name: "o/tested" })
      .closest("tr");
    expect(
      within(tested).getByText("Library: Parses feeds"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Auto-merge without build and test").nextSibling,
    ).toHaveTextContent("1");
  });

  it("filters by gate and offers an export", async () => {
    const user = userEvent.setup();
    render(<AssuranceView file={FILE} />);
    await user.selectOptions(screen.getByLabelText("Auto-merge gate"), "gap");
    const table = screen.getByRole("table", { name: "Functional assurance" });
    expect(
      within(table).getByRole("link", { name: "o/scan-only" }),
    ).toBeInTheDocument();
    expect(
      within(table).queryByRole("link", { name: "o/old" }),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /export/i })).toBeInTheDocument();
  });
});

describe("<BaselineEditor />", () => {
  it("saves the baseline with parsed job kinds", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn();
    render(
      <BaselineEditor
        repo="o/r"
        baseline={null}
        jobKinds={["build", "test"]}
        onSave={onSave}
        onCancel={() => {}}
      />,
    );
    await user.selectOptions(screen.getByLabelText("Kind"), "api");
    await user.type(screen.getByLabelText("Core function"), "Serves orders");
    await user.type(
      screen.getByLabelText("Declared job kinds"),
      "validate: build, test",
    );
    await user.click(screen.getByRole("button", { name: "Save baseline" }));
    expect(onSave).toHaveBeenCalledWith({
      full_name: "o/r",
      kind: "api",
      core_function: "Serves orders",
      validation_approach: "",
      not_applicable: false,
      job_kinds: { validate: ["build", "test"] },
    });
  });
});
