import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, cleanup } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import CollectSourceAction from "../src/components/Common/CollectSourceAction";
import { adminApi, ApiError } from "../src/services/adminApi";

const source = { id: 3, identifier: "Acme" };

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("<CollectSourceAction />", () => {
  it("requests a collection of the scoped source", async () => {
    vi.spyOn(adminApi, "session").mockResolvedValue({ csrf_token: "c" });
    const collect = vi
      .spyOn(adminApi, "collectSource")
      .mockResolvedValue({ requested: true });
    const onToast = vi.fn();
    const user = userEvent.setup();
    render(<CollectSourceAction source={source} onToast={onToast} />);

    await user.click(screen.getByRole("button", { name: "Collect Acme now" }));
    expect(collect).toHaveBeenCalledWith(3);
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Collecting Acme",
    );
    expect(onToast).toHaveBeenCalledWith("Collecting Acme", "info");
  });

  it("asks the admin to sign in when there is no session", async () => {
    vi.spyOn(adminApi, "session").mockRejectedValue(new ApiError(401, "x"));
    const collect = vi.spyOn(adminApi, "collectSource");
    const user = userEvent.setup();
    render(<CollectSourceAction source={source} />);

    await user.click(screen.getByRole("button", { name: "Collect Acme now" }));
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Sign in under Admin",
    );
    expect(collect).not.toHaveBeenCalled();
  });

  it("shows why a request was refused", async () => {
    vi.spyOn(adminApi, "session").mockResolvedValue({ csrf_token: "c" });
    vi.spyOn(adminApi, "collectSource").mockRejectedValue(
      new ApiError(409, {
        code: "busy",
        message:
          "Not started: a collection is running. Try again when it ends.",
      }),
    );
    const user = userEvent.setup();
    render(<CollectSourceAction source={source} />);

    await user.click(screen.getByRole("button", { name: "Collect Acme now" }));
    expect(await screen.findByRole("status")).toHaveTextContent(
      "a collection is running",
    );
  });
});
