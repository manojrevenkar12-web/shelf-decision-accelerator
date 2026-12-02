import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { gbp, signedPct, weekOf } from "../lib/format";
import fixture from "./fixture.json";

afterEach(() => vi.restoreAllMocks());
const ok = (body: unknown = fixture) => new Response(JSON.stringify(body));

describe("dashboard", () => {
  it("shows a skeleton, then every section", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(ok());
    render(<App />);
    expect(screen.getAllByLabelText("Loading results").length).toBeGreaterThan(0);
    await waitFor(() => expect(screen.getByRole("heading", { name: "Twelve weeks on one shelf" })).toBeTruthy());
    for (const h of [/What the decisions cost/, /Week by week/, /Onboarding a retailer/, /What if/, /Once it is live/]) {
      expect(screen.getByRole("heading", { name: h })).toBeTruthy();
    }
    expect(screen.getByRole("img", { name: /Cost per store per week/ })).toBeTruthy();
  });

  it("switches retailers and who decides", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(ok());
    render(<App />);
    const tabs = await screen.findAllByRole("tab");
    fireEvent.click(tabs[1]!);
    await waitFor(() => expect(tabs[1]!.getAttribute("aria-selected")).toBe("true"));
    const buyer = screen.getByRole("radio", { name: "Buyer's rule" });
    fireEvent.click(buyer);
    await waitFor(() => expect(buyer.getAttribute("aria-checked")).toBe("true"));
    expect(screen.getByRole("img", { name: /^Buyer's rule:/ })).toBeTruthy();
  });

  it("explains a failed load and retries", async () => {
    const spy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response("", { status: 500 })).mockResolvedValue(ok());
    render(<App />);
    await waitFor(() => expect(screen.getByRole("alert")).toBeTruthy());
    fireEvent.click(screen.getByText("Try again"));
    await waitFor(() => expect(screen.getByRole("heading", { name: "Twelve weeks on one shelf" })).toBeTruthy());
    expect(spy).toHaveBeenCalledTimes(2);
  });

  it("shows empty states", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({ ...fixture, stories: {}, designs: [], weekly: [], gates: [], shocks: [] }));
    render(<App />);
    await waitFor(() => expect(screen.getByText("No shelves in this snapshot")).toBeTruthy());
    expect(screen.getByText("No results yet")).toBeTruthy();
    expect(screen.getByText("No weekly results")).toBeTruthy();
  });

  it("opens the ablations", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(ok());
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: /ablations/ }));
    await waitFor(() => expect(screen.getByText(/without the data contract/)).toBeTruthy());
  });
});

describe("format", () => {
  it("writes money, changes and weeks plainly", () => {
    expect(gbp(1234.4)).toBe("£1,234");
    expect(signedPct(-0.754)).toBe("−75%");
    expect(weekOf(0)).toBe(1);
    expect(weekOf(42)).toBe(7);
  });
});
