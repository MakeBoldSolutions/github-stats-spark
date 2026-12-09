import { afterEach, describe, it, expect, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import SitesView from "../src/components/Sites/SitesView";
import MonitoredSitesSection from "../src/components/DrillDown/RepositoryDetail/sections/MonitoredSitesSection";
import SitesPanel, {
  applicationChoices,
} from "../src/components/Admin/SitesPanel";
import { adminApi, ApiError } from "../src/services/adminApi";
import { visibleSections } from "../src/config/sections";
import {
  failureText,
  isSitesPayload,
  scopeSitesFile,
  siteExportRows,
  siteRepositoryOptions,
  sitesForRepository,
  siteTotals,
  sortEnvironments,
  withCheckedRows,
} from "../src/utils/sites";

const uptime = (day, week, month) => ({
  "24h": { checks: 288, percent: day, avg_response_ms: 200 },
  "7d": { checks: 2016, percent: week, avg_response_ms: 210 },
  "30d": { checks: 8640, percent: month, avg_response_ms: 220 },
});

function env(id, overrides = {}) {
  return {
    id,
    application_id: 1,
    client: "Acme",
    project: "Web",
    application: "Shop",
    kind: "production",
    url: `https://site${id}.example.com/`,
    repositories: [`Acme/site${id}`],
    enabled: true,
    retired: false,
    state: "up",
    last_check: {
      checked_at: "2026-12-05T12:00:00+00:00",
      up: true,
      failure: null,
      detail: null,
      status_code: 200,
      response_ms: 180,
      final_url: `https://site${id}.example.com/`,
      redirects: [],
    },
    tls: {
      expires_at: "2027-03-01T00:00:00+00:00",
      days_left: 86,
      level: "ok",
    },
    uptime: uptime(100, 99.9, 99.5),
    daily: [],
    open_incident: null,
    incidents: [],
    ...overrides,
  };
}

const down = env(2, {
  application: "Api",
  state: "down",
  last_check: {
    checked_at: "2026-12-05T12:00:00+00:00",
    up: false,
    failure: "connect",
    detail: "connection refused",
    status_code: null,
    response_ms: 12,
    redirects: [],
  },
  tls: {
    expires_at: "2026-12-10T00:00:00+00:00",
    days_left: 4,
    level: "critical",
  },
  open_incident: {
    started_at: "2026-12-05T11:50:00+00:00",
    ended_at: null,
    failure: "connect",
    detail: "connection refused",
    failed_checks: 3,
  },
  incidents: [
    {
      started_at: "2026-12-05T11:50:00+00:00",
      ended_at: null,
      failure: "connect",
      detail: "connection refused",
      failed_checks: 3,
    },
  ],
});

function makeFile(environments = [env(1), down]) {
  return {
    schema_version: 1,
    generated_at: "2026-12-05T12:00:00+00:00",
    interval_seconds: 300,
    vantage: "observed from this host",
    environments,
  };
}

describe("site helpers", () => {
  it("recognises a sites payload", () => {
    expect(isSitesPayload(makeFile())).toBe(true);
    expect(isSitesPayload({ schema_version: 2, environments: [] })).toBe(false);
    expect(isSitesPayload(null)).toBe(false);
  });

  it("counts states and expiring certificates", () => {
    const totals = siteTotals([
      env(1),
      down,
      env(3, { state: "paused", tls: null }),
      env(4, { state: "unknown" }),
    ]);
    expect(totals).toMatchObject({
      total: 4,
      up: 1,
      down: 1,
      paused: 1,
      unknown: 1,
      tls: 1,
    });
  });

  it("lists down environments first", () => {
    const sorted = sortEnvironments([
      env(1),
      env(3, { state: "paused" }),
      down,
    ]);
    expect(sorted.map((e) => e.id)).toEqual([2, 1, 3]);
  });

  it("explains failures in plain language", () => {
    expect(failureText(down.last_check)).toBe(
      "Could not connect: connection refused",
    );
    expect(
      failureText({ up: false, failure: "http", detail: "HTTP 503" }),
    ).toBe("HTTP 503");
    expect(failureText(env(1).last_check)).toBe("");
  });

  it("lets a checked row stand until a newer export arrives", () => {
    const fresh = { ...down, state: "up" };
    fresh.last_check = {
      ...down.last_check,
      checked_at: "2026-12-05T12:03:00+00:00",
    };
    const rows = [env(1), down];
    expect(
      withCheckedRows(rows, { 2: fresh }, "2026-12-05T12:00:00+00:00")[1].state,
    ).toBe("up");
    expect(
      withCheckedRows(rows, { 2: fresh }, "2026-12-05T12:05:00+00:00")[1].state,
    ).toBe("down");
  });

  it("finds a repository's sites in any case, down first", () => {
    const shared = env(5, { repositories: ["Acme/site1", "Acme/api"] });
    const file = makeFile([env(1), down, shared]);
    expect(sitesForRepository(file, "acme/SITE1").map((e) => e.id)).toEqual([
      1, 5,
    ]);
    expect(sitesForRepository(null, "Acme/site1")).toEqual([]);
    expect(
      siteRepositoryOptions(file.environments).map((o) => o.value),
    ).toEqual(["Acme/api", "Acme/site1", "Acme/site2"]);
  });

  it("flattens rows for export", () => {
    const [row] = siteExportRows([down]);
    expect(row).toMatchObject({
      application: "Acme / Web / Api",
      state: "down",
      uptime_24h: 100,
      certificate_expires_at: "2026-12-10T00:00:00+00:00",
    });
  });
});

describe("scopeSitesFile", () => {
  const portfolio = {
    sources: [{ slug: "acme", type: "org", identifier: "Acme" }],
    repositories: [
      {
        full_name: "Acme/shop",
        client: "Acme",
        project: "Web",
        application: "Shop",
        sources: ["org:Acme"],
        classifications: { tier: ["core"] },
      },
      {
        full_name: "Acme/api",
        client: "Acme",
        project: "Web",
        application: "Api",
        sources: ["org:Acme"],
        classifications: {},
      },
    ],
  };
  const file = makeFile([
    env(1),
    down,
    env(3, { client: "Beta", application: "Blog" }),
    env(4, { client: null, project: "Tools", application: "Docs" }),
  ]);
  const scope = (overrides) => ({
    client: "",
    source: "",
    repo: "",
    filters: {},
    ...overrides,
  });

  it("keeps everything for the whole portfolio", () => {
    expect(scopeSitesFile(file, scope({}), portfolio)).toBe(file);
  });

  it("keeps a client's environments, including internal work", () => {
    const ids = (s) =>
      scopeSitesFile(file, scope(s), portfolio).environments.map((e) => e.id);
    expect(ids({ client: "acme" })).toEqual([1, 2]);
    expect(ids({ client: "~internal" })).toEqual([4]);
  });

  it("follows a repository or domain filter to its application", () => {
    const ids = (s) =>
      scopeSitesFile(file, scope(s), portfolio).environments.map((e) => e.id);
    expect(ids({ repo: "Acme/api" })).toEqual([2]);
    expect(ids({ filters: { tier: "core" } })).toEqual([1]);
  });
});

describe("SitesView", () => {
  it("summarises and lists environments with the vantage note", () => {
    render(<SitesView file={makeFile()} />);
    const tiles = screen.getAllByText(/^(Environments|Up|Down)$/);
    expect(tiles.length).toBeGreaterThanOrEqual(3);
    expect(
      screen.getByText(/observed from this host, checked every 5 minutes/),
    ).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Environments" });
    const rows = within(table).getAllByRole("row");
    expect(within(rows[1]).getByText("Api")).toBeInTheDocument(); // down first
    expect(
      within(rows[1]).getByText("Could not connect: connection refused"),
    ).toBeInTheDocument();
    expect(within(rows[1]).getByText("Expires very soon")).toBeInTheDocument();
    expect(
      within(rows[2]).getByText("100% / 99.9% / 99.5%"),
    ).toBeInTheDocument();
  });

  it("filters by state", async () => {
    const user = userEvent.setup();
    render(<SitesView file={makeFile()} />);
    await user.selectOptions(screen.getByLabelText("State"), "up");
    expect(screen.getByText("Showing 1 environment")).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Environments" });
    expect(within(table).queryByText("Api")).not.toBeInTheDocument();
  });

  it("lists open incidents as ongoing", () => {
    render(<SitesView file={makeFile()} />);
    const table = screen.getByRole("table", { name: "Incidents" });
    expect(within(table).getByText("Ongoing")).toBeInTheDocument();
    expect(
      within(table).getByText("Acme / Web / Api · Production"),
    ).toBeInTheDocument();
  });

  it("offers Check now only on down sites and shows the recovery", async () => {
    const user = userEvent.setup();
    vi.spyOn(adminApi, "session").mockResolvedValue({ csrf_token: "t" });
    const check = vi.spyOn(adminApi, "checkEnvironment").mockResolvedValue({
      ...down,
      state: "up",
      open_incident: null,
      last_check: {
        ...env(2).last_check,
        checked_at: "2026-12-05T12:03:00+00:00",
      },
    });
    const onToast = vi.fn();
    render(<SitesView file={makeFile()} onToast={onToast} />);

    const buttons = screen.getAllByRole("button", { name: /^Check .* now$/ });
    expect(buttons).toHaveLength(1);
    await user.click(
      screen.getByRole("button", { name: "Check site2.example.com now" }),
    );
    expect(check).toHaveBeenCalledWith(2);
    await waitFor(() =>
      expect(onToast).toHaveBeenCalledWith(
        "site2.example.com is up",
        "success",
      ),
    );
    expect(
      screen.queryByRole("button", { name: /^Check .* now$/ }),
    ).not.toBeInTheDocument();
    vi.restoreAllMocks();
  });

  it("reports a site that is still down", async () => {
    const user = userEvent.setup();
    vi.spyOn(adminApi, "session").mockResolvedValue({ csrf_token: "t" });
    vi.spyOn(adminApi, "checkEnvironment").mockResolvedValue({
      ...down,
      last_check: {
        ...down.last_check,
        checked_at: "2026-12-05T12:03:00+00:00",
      },
    });
    const onToast = vi.fn();
    render(<SitesView file={makeFile()} onToast={onToast} />);
    await user.click(
      screen.getByRole("button", { name: "Check site2.example.com now" }),
    );
    await waitFor(() =>
      expect(onToast).toHaveBeenCalledWith(
        "site2.example.com is still down: Could not connect: connection refused",
        "error",
      ),
    );
    vi.restoreAllMocks();
  });

  it("opens a site's repository and filters by repository", async () => {
    const user = userEvent.setup();
    const onOpen = vi.fn();
    const onRepositoryChange = vi.fn();
    const { rerender } = render(
      <SitesView
        file={makeFile()}
        onOpenRepository={onOpen}
        onRepositoryChange={onRepositoryChange}
      />,
    );
    await user.click(
      screen.getByRole("button", { name: "Open Acme/site2 details" }),
    );
    expect(onOpen).toHaveBeenCalledWith("Acme/site2");

    await user.selectOptions(screen.getByLabelText("Repository"), "Acme/site1");
    expect(onRepositoryChange).toHaveBeenCalledWith("Acme/site1");
    rerender(
      <SitesView
        file={makeFile()}
        onOpenRepository={onOpen}
        repository="acme/site1"
        onRepositoryChange={onRepositoryChange}
      />,
    );
    expect(screen.getByText("Showing 1 environment")).toBeInTheDocument();
    expect(screen.getByLabelText("Repository")).toHaveValue("Acme/site1");
  });

  it("says when no environment is in scope", () => {
    render(<SitesView file={makeFile([])} />);
    expect(screen.getByRole("status")).toHaveTextContent(
      "No websites are registered",
    );
  });
});

describe("MonitoredSitesSection", () => {
  it("lists the repository's sites and opens them in Sites", async () => {
    const user = userEvent.setup();
    const onOpenSites = vi.fn();
    render(
      <MonitoredSitesSection
        sites={[down, env(1)]}
        expanded
        onToggle={vi.fn()}
        onOpenSites={onOpenSites}
      />,
    );
    expect(screen.getByText("site2.example.com")).toBeInTheDocument();
    expect(
      screen.getByText("Could not connect: connection refused"),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Open in Sites" }));
    expect(onOpenSites).toHaveBeenCalled();
  });

  it("shows nothing for a repository without sites", () => {
    const { container } = render(
      <MonitoredSitesSection sites={[]} onToggle={vi.fn()} />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});

describe("Sites section", () => {
  it("is offered only when site data exists", () => {
    expect(visibleSections({}).map((s) => s.id)).not.toContain("sites");
    expect(visibleSections({ sites: true }).map((s) => s.id)).toContain(
      "sites",
    );
  });
});

describe("SitesPanel", () => {
  afterEach(() => vi.restoreAllMocks());

  const tree = [
    {
      id: 1,
      name: "Acme",
      retired: false,
      projects: [
        {
          id: 10,
          name: "Web",
          retired: false,
          applications: [
            { id: 100, name: "Shop", retired: false },
            { id: 101, name: "Old", retired: true },
          ],
        },
      ],
    },
    {
      id: null,
      name: "Internal",
      projects: [
        { id: 20, name: "Tools", applications: [{ id: 200, name: "Docs" }] },
      ],
    },
  ];

  it("offers only active applications", () => {
    expect(applicationChoices(tree)).toEqual([
      { value: "100", label: "Acme / Web / Shop" },
      { value: "200", label: "Internal / Tools / Docs" },
    ]);
  });

  it("adds an environment and shows a refusal", async () => {
    const user = userEvent.setup();
    vi.spyOn(adminApi, "portfolio").mockResolvedValue(tree);
    vi.spyOn(adminApi, "environments").mockResolvedValue([]);
    const add = vi
      .spyOn(adminApi, "addEnvironment")
      .mockRejectedValueOnce(
        new ApiError(422, {
          code: "invalid",
          message: "localhost is not a public internet host name",
        }),
      )
      .mockResolvedValueOnce({ id: 5 });
    render(<SitesPanel onUnauthorized={vi.fn()} />);

    await waitFor(() =>
      expect(
        screen.getByRole("option", { name: "Acme / Web / Shop" }),
      ).toBeInTheDocument(),
    );
    await user.selectOptions(screen.getByLabelText("Application"), "100");
    await user.type(screen.getByLabelText("URL"), "http://localhost/");
    await user.click(screen.getByRole("button", { name: "Add environment" }));
    expect(
      await screen.findByText("localhost is not a public internet host name"),
    ).toBeInTheDocument();
    expect(add).toHaveBeenCalledWith(100, {
      kind: "production",
      url: "http://localhost/",
    });

    await user.clear(screen.getByLabelText("URL"));
    await user.type(screen.getByLabelText("URL"), "https://shop.example.com");
    await user.click(screen.getByRole("button", { name: "Add environment" }));
    expect(
      await screen.findByText(/Added https:\/\/shop.example.com/),
    ).toBeInTheDocument();
  });

  it("pauses and retires but never deletes", async () => {
    const user = userEvent.setup();
    vi.spyOn(adminApi, "portfolio").mockResolvedValue(tree);
    vi.spyOn(adminApi, "environments").mockResolvedValue([
      { ...env(7), retired: false, enabled: true },
    ]);
    const edit = vi.spyOn(adminApi, "editEnvironment").mockResolvedValue({});
    render(<SitesPanel onUnauthorized={vi.fn()} />);

    const pause = await screen.findByRole("button", {
      name: /Pause checks for/,
    });
    await user.click(pause);
    expect(edit).toHaveBeenCalledWith(7, { enabled: false });
    await user.click(screen.getByRole("button", { name: /^Retire / }));
    expect(edit).toHaveBeenCalledWith(7, { retired: true });
    expect(
      screen.queryByRole("button", { name: /Delete/ }),
    ).not.toBeInTheDocument();
  });
});
