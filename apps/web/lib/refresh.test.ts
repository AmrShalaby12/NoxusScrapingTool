import { describe, expect, it } from "vitest";
import { parseLinkedInLinks } from "./refresh";

describe("parseLinkedInLinks", () => {
  it("keeps one pasted link per non-empty line and trims pasted quotes", () => {
    expect(
      parseLinkedInLinks(
        "\n'https://www.linkedin.com/in/ada-lovelace'\n\nhttps://www.linkedin.com/in/grace-hopper\n",
      ),
    ).toEqual([
      { profile_url: "https://www.linkedin.com/in/ada-lovelace" },
      { profile_url: "https://www.linkedin.com/in/grace-hopper" },
    ]);
  });
});
