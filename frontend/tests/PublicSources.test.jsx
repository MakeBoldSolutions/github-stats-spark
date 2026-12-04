import { describe, it, expect, vi, afterEach } from "vitest";
import {
  render,
  screen,
  fireEvent,
  renderHook,
  waitFor,
} from "@testing-library/react";
import SourcePicker from "@/components/Common/SourcePicker";
import usePublicSources from "@/hooks/usePublicSources";

const SOURCES = [
  { slug: "makeboldsolutions", identifier: "MakeBoldSolutions", type: "user" },
  { slug: "sharesmallbiz", identifier: "ShareSmallBiz", type: "org" },
  { slug: "acme--widget", identifier: "Acme/Widget", type: "repo" },
];

afterEach(() => vi.unstubAllGlobals());

describe("<SourcePicker />", () => {
  it("lists every published source and opens the chosen one", () => {
    const onSelect = vi.fn();
    render(
      <SourcePicker
        sources={SOURCES}
        current="makeboldsolutions"
        onSelect={onSelect}
      />,
    );
    const select = screen.getByLabelText("Source");
    expect(select).toHaveValue("makeboldsolutions");
    expect(
      screen.getByRole("option", { name: "ShareSmallBiz (organization)" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("option", { name: "Acme/Widget (repository)" }),
    ).toBeInTheDocument();

    fireEvent.change(select, { target: { value: "sharesmallbiz" } });
    expect(onSelect).toHaveBeenCalledWith("sharesmallbiz");
  });

  it("asks for a choice when the current source is not published", () => {
    render(
      <SourcePicker sources={SOURCES} current="gone" onSelect={vi.fn()} />,
    );
    expect(screen.getByLabelText("Source")).toHaveValue("");
    expect(
      screen.getByRole("option", { name: "Choose a source" }),
    ).toBeInTheDocument();
  });

  it("is hidden when there is nothing to switch to", () => {
    const { container } = render(
      <SourcePicker
        sources={SOURCES.slice(0, 1)}
        current="makeboldsolutions"
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});

describe("usePublicSources", () => {
  it("reads data/sources.json on the public site", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: true,
        json: async () => ({ sources: [...SOURCES, { bad: 1 }] }),
      })),
    );
    const { result } = renderHook(() => usePublicSources(true));
    await waitFor(() => expect(result.current).toHaveLength(3));
    expect(fetch.mock.calls[0][0]).toMatch(/data\/sources\.json$/);
  });

  it("does not fetch when self-hosted, and tolerates a missing index", async () => {
    const fetchMock = vi.fn(async () => ({ ok: false }));
    vi.stubGlobal("fetch", fetchMock);
    const { result: selfHosted } = renderHook(() => usePublicSources(false));
    expect(selfHosted.current).toEqual([]);
    expect(fetchMock).not.toHaveBeenCalled();

    const { result } = renderHook(() => usePublicSources(true));
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(result.current).toEqual([]);
  });
});
