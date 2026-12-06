import { describe, it, expect, vi, afterEach, beforeEach } from "vitest";
import { render, screen, cleanup } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import RepositoriesPanel from "../src/components/Admin/RepositoriesPanel";
import {
  installSignInRedirect,
  isProtectedDataUrl,
  resumeAfterSignIn,
} from "../src/services/authGate";
import { adminApi } from "../src/services/adminApi";
import { offlineStorage } from "../src/services/offlineStorage";

const ORIGIN = "http://localhost:3000";

function fakeWindow(status) {
  const store = new Map();
  return {
    fetch: vi.fn().mockResolvedValue({ status, ok: status < 400 }),
    location: { origin: ORIGIN, hash: "#overview", reload: vi.fn() },
    sessionStorage: {
      getItem: (k) => (store.has(k) ? store.get(k) : null),
      setItem: (k, v) => store.set(k, v),
      removeItem: (k) => store.delete(k),
    },
  };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("generated data needs sign-in", () => {
  beforeEach(() => {
    vi.spyOn(offlineStorage, "clear").mockResolvedValue(undefined);
  });

  it("recognises only same-origin /data/ and /output/ paths", () => {
    expect(isProtectedDataUrl("/data/portfolio.json", ORIGIN)).toBe(true);
    expect(isProtectedDataUrl(`${ORIGIN}/output/users/a/x.svg`, ORIGIN)).toBe(
      true,
    );
    expect(isProtectedDataUrl("/api/session", ORIGIN)).toBe(false);
    expect(isProtectedDataUrl("https://other.example/data/x", ORIGIN)).toBe(
      false,
    );
  });

  it("sends the browser to sign-in when data answers 401", async () => {
    const win = fakeWindow(401);
    installSignInRedirect(win);
    const response = await win.fetch("/data/portfolio.json");
    expect(response.status).toBe(401);
    expect(win.location.hash).toBe("#admin");
    expect(offlineStorage.clear).toHaveBeenCalled();

    // After signing in, the dashboard reloads with the data.
    expect(resumeAfterSignIn(win)).toBe(true);
    expect(win.location.reload).toHaveBeenCalled();
    expect(resumeAfterSignIn(win)).toBe(false); // only once
  });

  it("leaves API 401s and successful data alone", async () => {
    const denied = fakeWindow(401);
    installSignInRedirect(denied);
    await denied.fetch("/api/sources");
    expect(denied.location.hash).toBe("#overview");

    const ok = fakeWindow(200);
    installSignInRedirect(ok);
    await ok.fetch("/data/portfolio.json");
    expect(ok.location.hash).toBe("#overview");
    expect(resumeAfterSignIn(ok)).toBe(false);
  });
});

const repo = (name, extra = {}) => ({
  full_name: name,
  description: null,
  is_fork: false,
  is_private: false,
  is_archived: false,
  excluded: false,
  include_fork: false,
  stewarded: true,
  exclusion_reason: null,
  exclusion_label: null,
  client: null,
  project: null,
  application: null,
  sources: [{ id: 1, type: "org", identifier: "Acme" }],
  classifications: {},
  ...extra,
});

describe("<RepositoriesPanel /> stewardship", () => {
  beforeEach(() => {
    vi.spyOn(adminApi, "repositories").mockResolvedValue([
      repo("Acme/app"),
      repo("Acme/old", {
        is_archived: true,
        stewarded: false,
        exclusion_reason: "archived",
        exclusion_label: "Archived",
      }),
      repo("Acme/forked", {
        is_fork: true,
        stewarded: false,
        exclusion_reason: "fork",
        exclusion_label: "Fork (not included)",
      }),
    ]);
    vi.spyOn(adminApi, "portfolio").mockResolvedValue([]);
    vi.spyOn(adminApi, "domains").mockResolvedValue([]);
  });

  it("lists each repository left out with its reason", async () => {
    const user = userEvent.setup();
    render(<RepositoriesPanel onUnauthorized={() => {}} />);
    await user.selectOptions(
      await screen.findByLabelText("Show"),
      "not-stewarded",
    );
    expect(screen.getByText("Not stewarded: Archived")).toBeInTheDocument();
    expect(
      screen.getByText("Not stewarded: Fork (not included)"),
    ).toBeInTheDocument();
    expect(screen.queryByText("Acme/app")).not.toBeInTheDocument();
  });

  it("includes a fork on demand", async () => {
    const edit = vi.spyOn(adminApi, "editRepository").mockResolvedValue({});
    const user = userEvent.setup();
    render(<RepositoriesPanel onUnauthorized={() => {}} />);
    await user.click(await screen.findByLabelText("Include this fork"));
    expect(edit).toHaveBeenCalledWith({
      full_name: "Acme/forked",
      include_fork: true,
    });
  });
});
