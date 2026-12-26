import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import InfrastructureView from "../src/components/Sites/InfrastructureView";
import InventoryImport from "../src/components/Sites/InventoryImport";
import { adminApi, ApiError } from "../src/services/adminApi";

const property = {
  id: 1,
  name: "Example demo",
  application_id: null,
  repository_name: null,
  status: "redirect-pending",
  next_action: "Validate old links",
  replacement_url: "https://demo.example.com/",
  observed_on: "2026-12-12",
  monitoring: [],
  facts: {
    iis: {
      site_name: "old-demo",
      application_pool: "demo-pool",
      physical_path: "C:\\sites\\demo",
      state_at_export: "Started",
      bindings: ["https *:443:old.example.com"],
    },
    hostnames: [
      {
        hostname: "old.example.com",
        dns_verification: "matched-record",
        cloudflare: {
          type: "CNAME",
          target: "origin.example.com",
          proxied: true,
          observed_on: "2026-12-12",
        },
      },
    ],
    runtime: { source_target: "net11.0", public_runtime: null },
    consolidation: { status: "redirect-pending" },
    repository_relationship: {
      confidence: "candidate",
      candidates: [{ name: "MakeBoldSolutions/demo", is_private: true }],
    },
  },
};
const inventory = {
  properties: [property],
  imports: [{ observed_on: "2026-12-12" }],
  summary: {
    properties: 1,
    hostnames: 1,
    needs_mapping: 1,
    redirect_pending: 1,
  },
};

beforeEach(() => {
  vi.spyOn(adminApi, "infrastructure").mockResolvedValue(inventory);
  vi.spyOn(adminApi, "portfolio").mockResolvedValue([]);
  vi.spyOn(adminApi, "session").mockResolvedValue({ csrf_token: "test" });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Private web properties", () => {
  it("shows independent VM and Cloudflare freshness and collector failure", async () => {
    const reported = structuredClone(property);
    reported.freshness = {
      vm: { status: "stale", observed_at: "2026-12-12T10:00:00Z" },
    };
    reported.facts.hostnames[0].cloud_freshness = {
      status: "fresh",
      observed_at: "2026-12-22T10:00:00Z",
    };
    adminApi.infrastructure.mockResolvedValue({
      ...inventory,
      properties: [reported],
      collectors: [
        {
          name: "cloudflare:test-zone",
          status: "failed",
          last_success_at: null,
        },
      ],
    });
    render(<InfrastructureView />);
    expect(await screen.findByText("VM: stale")).toBeInTheDocument();
    expect(
      screen.getByText(/old.example.com: Cloudflare fresh/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/cloudflare:test-zone: failed/),
    ).toBeInTheDocument();
  });

  it("shows VM deployment evidence and retained transition outcomes", async () => {
    const user = userEvent.setup();
    const reported = structuredClone(property);
    reported.repository_name = "example/chosen";
    reported.facts.server = { key: "vm-a", computer_name: "VM-A" };
    reported.facts.observed_at = "2026-12-12T10:00:00Z";
    reported.facts.deployment = {
      assembly: "Example.dll",
      product_version: "1.2.3",
      commit_sha: "a".repeat(40),
      target_framework: "net11.0",
    };
    reported.transition_history = [
      {
        plan_id: "b".repeat(32),
        status: "Accepted",
        step: "Complete",
        started_at: "2026-12-12T09:00:00Z",
        completed_at: "2026-12-12T09:05:00Z",
        previous_path: "C:\\legacy",
        release_path: "C:\\managed",
        restore_test_status: "Restore test waived by owner",
      },
    ];
    adminApi.infrastructure.mockResolvedValue({
      ...inventory,
      properties: [reported],
    });
    render(<InfrastructureView />);
    await user.click(
      await screen.findByRole("button", { name: "Example demo" }),
    );
    expect(screen.getByText(/VM-A/)).toBeInTheDocument();
    expect(screen.getByText(/Example.dll/)).toBeInTheDocument();
    expect(screen.getByText("a".repeat(40))).toBeInTheDocument();
    expect(
      screen.getByText(/does not verify source provenance/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Restore test waived by owner/),
    ).toBeInTheDocument();
    expect(
      screen.getAllByRole("link", { name: "example/chosen" })[0],
    ).toHaveAttribute("href", "https://github.com/example/chosen");
  });

  it("opens hostless sites without inventing a public URL", async () => {
    const user = userEvent.setup();
    const hostless = structuredClone(property);
    hostless.facts.hostnames = [];
    adminApi.infrastructure.mockResolvedValue({
      ...inventory,
      properties: [hostless],
    });
    render(<InfrastructureView />);
    await user.click(
      await screen.findByRole("button", { name: "Example demo" }),
    );
    expect(screen.getByLabelText("URL to monitor")).toHaveValue("");
    expect(
      screen.getByRole("button", { name: "Start monitoring this URL" }),
    ).toBeDisabled();
  });
  it("requires sign-in and clears private rows on a failed session", async () => {
    adminApi.infrastructure.mockRejectedValue(
      new ApiError(401, "sign in required"),
    );
    render(<InfrastructureView />);
    expect(await screen.findByText(/Sign in under/)).toBeInTheDocument();
    expect(screen.queryByText("old.example.com")).not.toBeInTheDocument();
  });

  it("shows snapshot facts without treating IIS Started as live health", async () => {
    const user = userEvent.setup();
    render(<InfrastructureView />);
    expect(await screen.findByText("old.example.com")).toBeInTheDocument();
    expect(screen.getByText("Needs review (candidate)")).toBeInTheDocument();
    expect(screen.getByText("Not monitored")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Example demo" }));
    expect(screen.getByText("Started")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Start monitoring this URL" }),
    ).toBeDisabled();
    expect(screen.getByText(/private reference/)).toBeInTheDocument();
  });

  it("filters by hostname and saves a reviewed mapping and next action", async () => {
    const user = userEvent.setup();
    const edit = vi
      .spyOn(adminApi, "editWebProperty")
      .mockResolvedValue(inventory);
    render(<InfrastructureView />);
    await screen.findByText("old.example.com");
    await user.type(screen.getByLabelText("Find a web property"), "other-site");
    expect(screen.queryByText("old.example.com")).not.toBeInTheDocument();
    await user.clear(screen.getByLabelText("Find a web property"));
    await user.click(screen.getByRole("button", { name: "Example demo" }));
    await user.type(
      screen.getByLabelText("Confirmed repository"),
      "MakeBoldSolutions/demo",
    );
    await user.click(screen.getByRole("button", { name: "Save property" }));
    await waitFor(() =>
      expect(edit).toHaveBeenCalledWith(
        1,
        expect.objectContaining({
          repository_name: "MakeBoldSolutions/demo",
          next_action: "Validate old links",
          application_id: null,
        }),
      ),
    );
  });

  it("previews an upload and requires explicit private-inventory consent", async () => {
    const user = userEvent.setup();
    const onImported = vi.fn();
    vi.spyOn(adminApi, "previewInfrastructure").mockResolvedValue({
      observed_on: "2026-12-12",
      new: 1,
      updated: 0,
      unchanged: 0,
      properties: [
        {
          key: "1",
          name: "Example demo",
          action: "new",
          relationship: property.facts.repository_relationship,
        },
      ],
    });
    const imported = vi
      .spyOn(adminApi, "importInfrastructure")
      .mockResolvedValue({ already_imported: false });
    render(
      <InventoryImport onImported={onImported} onUnauthorized={vi.fn()} />,
    );
    await user.click(screen.getByText("Import IIS and Cloudflare inventory"));
    const file = new File(['{"schema_version":1}'], "inventory.json", {
      type: "application/json",
    });
    file.text = vi.fn().mockResolvedValue('{"schema_version":1}');
    await user.upload(screen.getByLabelText("Inventory JSON"), file);
    await user.click(screen.getByRole("button", { name: "Preview inventory" }));
    const button = await screen.findByRole("button", {
      name: "Import 1 properties",
    });
    expect(button).toBeDisabled();
    expect(imported).not.toHaveBeenCalled();
    await user.click(screen.getByRole("checkbox"));
    await user.click(button);
    await waitFor(() =>
      expect(imported).toHaveBeenCalledWith({ schema_version: 1 }, true),
    );
    expect(onImported).toHaveBeenCalledOnce();
  });
});
