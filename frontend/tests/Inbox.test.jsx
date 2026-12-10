import { describe, it, expect, afterEach, vi, beforeEach } from "vitest";
import { render, screen, cleanup, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import InboxView from "../src/components/Maintenance/InboxView";
import {
  commandsFor,
  dispositionProblem,
  scopeFindings,
} from "../src/utils/inbox";
import { adminApi } from "../src/services/adminApi";

vi.mock("../src/services/adminApi", () => ({
  adminApi: {
    inbox: vi.fn(),
    session: vi.fn(),
    recordDisposition: vi.fn(),
  },
}));

const finding = (key, extra = {}) => ({
  key,
  kind: "pull_request",
  repository: "o/r",
  repository_url: "https://github.com/o/r",
  level: 3,
  level_label: "Neglected pull request",
  core: false,
  title: `#7 Bump ${key}`,
  reasons: ["Checks failing"],
  recommendation: "Rebase it.",
  policy: "Policy.",
  validation: "Checks pass.",
  links: [{ label: "Pull request", url: "https://github.com/o/r/pull/7" }],
  dispositions: ["merge_after_validation", "defer", "investigate"],
  commands: {
    investigate: ["gh pr view 7 --repo o/r"],
    merge_after_validation: [
      "gh pr checks 7 --repo o/r",
      "gh pr merge 7 --repo o/r --merge",
    ],
    defer: [],
  },
  disposition: null,
  deferred: false,
  review_due: false,
  ...extra,
});

const INBOX = {
  findings: [
    finding("a"),
    finding("b", {
      repository: "x/other",
      title: "Out of scope",
    }),
    finding("publication", {
      repository: null,
      kind: "publication",
      title: "Pages publication failed",
      level: 5,
      level_label: "Availability",
    }),
    finding("c", {
      title: "Deferred one",
      deferred: true,
      disposition: {
        disposition: "defer",
        review_on: "2099-01-01",
        decided_by: "admin",
        decided_at: "2026-12-01T00:00:00+00:00",
        note: "waiting on vendor",
      },
    }),
  ],
  resolved: [],
};

beforeEach(() => {
  adminApi.inbox.mockResolvedValue(INBOX);
  adminApi.session.mockResolvedValue({});
  adminApi.recordDisposition.mockResolvedValue({});
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("inbox helpers", () => {
  it("scopes findings to repositories and keeps unowned ones", () => {
    const keys = scopeFindings(INBOX.findings, ["O/R"]).map((f) => f.key);
    expect(keys).toEqual(["a", "publication", "c"]);
  });

  it("shows the commands of the current disposition, else investigate", () => {
    expect(commandsFor(finding("a")).lines).toEqual([
      "gh pr view 7 --repo o/r",
    ]);
    const decided = finding("a", {
      disposition: { disposition: "merge_after_validation" },
    });
    expect(commandsFor(decided).lines[1]).toBe(
      "gh pr merge 7 --repo o/r --merge",
    );
  });

  it("requires a reason and a future date to defer", () => {
    const today = "2026-12-09";
    expect(dispositionProblem({ disposition: "", note: "" }, today)).toMatch(
      /Choose/,
    );
    expect(
      dispositionProblem(
        { disposition: "defer", note: "", review_on: "" },
        today,
      ),
    ).toMatch(/reason/);
    expect(
      dispositionProblem(
        { disposition: "defer", note: "x", review_on: today },
        today,
      ),
    ).toMatch(/future/);
    expect(
      dispositionProblem(
        { disposition: "defer", note: "x", review_on: "2026-12-10" },
        today,
      ),
    ).toBeNull();
    expect(
      dispositionProblem({ disposition: "investigate", note: "" }, today),
    ).toBeNull();
  });
});

describe("InboxView", () => {
  it("lists findings in scope with evidence, commands and deferral", async () => {
    render(<InboxView repositories={["o/r"]} />);
    const first = await screen.findByRole("article", { name: "#7 Bump a" });
    expect(within(first).getByText("Neglected pull request")).toBeTruthy();
    expect(within(first).getByText("Checks failing")).toBeTruthy();
    expect(within(first).getByText("gh pr view 7 --repo o/r")).toBeTruthy();
    expect(screen.queryByText("Out of scope")).toBeNull();
    expect(screen.getByText("Pages publication failed")).toBeTruthy();
    const deferred = screen.getByRole("article", { name: "Deferred one" });
    expect(deferred.className).toMatch(/deferred/);
    expect(
      within(deferred).getByText("Deferred until 2099-01-01"),
    ).toBeTruthy();
  });

  it("records a disposition and reloads", async () => {
    const user = userEvent.setup();
    render(<InboxView repositories={["o/r"]} />);
    const first = await screen.findByRole("article", { name: "#7 Bump a" });
    await user.click(within(first).getByRole("button", { name: "Decide" }));
    await user.selectOptions(
      within(first).getByLabelText("Disposition"),
      "investigate",
    );
    await user.type(within(first).getByLabelText("Note"), "looking");
    await user.click(within(first).getByRole("button", { name: "Record" }));
    expect(adminApi.recordDisposition).toHaveBeenCalledWith({
      finding_key: "a",
      disposition: "investigate",
      note: "looking",
      review_on: null,
    });
    expect(adminApi.inbox).toHaveBeenCalledTimes(2);
  });

  it("asks to sign in when the session is missing", async () => {
    adminApi.inbox.mockRejectedValue(
      Object.assign(new Error("sign in"), { status: 401 }),
    );
    render(<InboxView repositories={["o/r"]} />);
    expect(
      await screen.findByText(
        /Sign in under Admin to see the maintenance inbox/,
      ),
    ).toBeTruthy();
  });
});
