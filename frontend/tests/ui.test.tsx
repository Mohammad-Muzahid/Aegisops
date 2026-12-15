import { scheduleError } from "@/features/schedule";
import { render, screen } from "@testing-library/react";
import { ThemeProvider } from "@mui/material";
import { describe, expect, it, vi, afterEach } from "vitest";
import { KindChip, StatusChip, pct } from "@/components/ui";
import { makeTheme } from "@/theme/theme";
import { api } from "@/services/api";

const wrap = (ui: React.ReactNode) => render(<ThemeProvider theme={makeTheme("light")}>{ui}</ThemeProvider>);

describe("status and statement chips", () => {
  it("shows status as text, not colour alone", () => {
    wrap(<StatusChip label="awaiting_approval" tone="serious" />);
    expect(screen.getByText("awaiting approval")).toBeInTheDocument();
  });
  it("labels the certainty of a statement", () => {
    wrap(<KindChip kind="hypothesis" />);
    expect(screen.getByText("HYPOTHESIS")).toBeInTheDocument();
  });
  it("formats percentages and missing values", () => {
    expect(pct(0.1234)).toBe("12.3%");
    expect(pct(null)).toBe("—");
  });
});

describe("api client", () => {
  afterEach(() => vi.restoreAllMocks());
  it("names the person for the audit trail and surfaces API errors", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "The approver role is required", code: "forbidden" }), { status: 403 }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(api("/approvals")).rejects.toThrow("The approver role is required");
    const headers = fetchMock.mock.calls[0][1].headers as Record<string, string>;
    expect(headers["X-AegisOps-User"]).toBe("local-dev");
    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/approvals");
  });
});

describe("check interval", () => {
  it("accepts 10 seconds to 30 days and explains the rest", () => {
    expect(scheduleError("10", "seconds")).toBeNull();
    expect(scheduleError("30", "days")).toBeNull();
    expect(scheduleError("9", "seconds")).toMatch(/10 seconds/);
    expect(scheduleError("31", "days")).toMatch(/30 days/);
    expect(scheduleError("1.5", "hours")).toMatch(/whole number/);
  });
});
