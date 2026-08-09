import { describe, expect, it } from "vitest";
import { cn } from "./utils";

describe("cn", () => {
  it("merges competing Tailwind classes", () => {
    expect(cn("px-2", "px-4")).toBe("px-4");
  });
});
