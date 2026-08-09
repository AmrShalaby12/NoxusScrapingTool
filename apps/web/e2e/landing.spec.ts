import { expect, test } from "@playwright/test";

test("landing page exposes the product and registration", async ({ page }) => {
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Noxus Scrape Cloud" }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Create workspace" }),
  ).toBeVisible();
});

test("seeded user can sign in and run the website metadata Actor", async ({
  page,
}) => {
  await page.goto("/login");
  await page.getByLabel("Email").fill("admin@noxus.local");
  await page.getByLabel("Password").fill("ChangeMe123!");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL("**/dashboard");

  await page.goto("/actors");
  const metadataActor = page
    .locator("article")
    .filter({ hasText: "Website Metadata Collector" });
  await metadataActor.getByRole("link", { name: "Configure" }).click();
  await page.getByPlaceholder("One value per line").fill("https://example.com");
  await page.getByRole("button", { name: "Run Actor" }).click();
  await page.waitForURL("**/runs/**", { timeout: 90_000 });
  await expect(page.getByText("succeeded", { exact: true })).toBeVisible({
    timeout: 90_000,
  });
});

test("an expired stored session does not block a new sign-in", async ({ page }) => {
  await page.goto("/login");
  await page.evaluate(() =>
    window.localStorage.setItem(
      "noxus_session",
      JSON.stringify({
        access: "expired-access-token",
        refresh: "expired-refresh-token",
        organization: "stale-workspace",
      }),
    ),
  );
  await page.getByLabel("Email").fill("admin@noxus.local");
  await page.getByLabel("Password").fill("ChangeMe123!");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL("**/dashboard");
});

async function signIn(page: import("@playwright/test").Page) {
  await page.goto("/login");
  await page.getByLabel("Email").fill("admin@noxus.local");
  await page.getByLabel("Password").fill("ChangeMe123!");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL("**/dashboard");
}

test("LinkedIn Actor drives the user-mediated browser sign-in", async ({
  page,
}) => {
  await signIn(page);

  await page.goto("/actors/linkedin-profile-collector");
  await expect(
    page.getByRole("heading", { name: "LinkedIn Profile Collector" }),
  ).toBeVisible();
  // Without the helper extension the page must say so rather than pretend.
  await expect(
    page.getByText("The Noxus Browser Helper is not installed."),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Open LinkedIn and run" }),
  ).toBeVisible();
  await page.goto("/actors");
  await expect(
    page.getByRole("heading", { name: "LinkedIn Jobs Search" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "LinkedIn People Search" }),
  ).toBeVisible();
});

test("Store shows every shelf and filters by category", async ({ page }) => {
  await signIn(page);
  await page.goto("/store");

  await expect(page.getByRole("heading", { name: "Noxus Store" })).toBeVisible();
  for (const shelf of [
    "All Actors",
    "Rising stars",
    "Popular Actors from the community",
  ]) {
    await expect(page.getByRole("heading", { name: shelf })).toBeVisible();
  }
  await expect(page.getByText("noxus/linkedin-jobs-search").first()).toBeVisible();

  await page.getByRole("button", { name: /^Jobs/ }).click();
  await expect(page.getByText("noxus/linkedin-jobs-search").first()).toBeVisible();
  await expect(page.getByText("noxus/http-json-collector")).toHaveCount(0);
});

test("job and talent search offers both modes with their own filters", async ({
  page,
}) => {
  await signIn(page);
  await page.goto("/search");

  await page.getByLabel("Job title or keywords").fill("Backend Developer");
  await page.getByLabel("City").fill("Cairo");
  await page.getByLabel("Country").fill("Egypt");
  await page.getByLabel("Date posted").selectOption("past_week");
  await expect(page.getByRole("button", { name: "Mid-Senior" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Remote" })).toBeVisible();

  await page.getByRole("button", { name: /Developers & talent/ }).click();
  await expect(page.getByLabel("Role or keywords")).toBeVisible();
  await expect(page.getByLabel("Skills")).toBeVisible();
  await expect(page.getByRole("button", { name: "3rd+" })).toBeVisible();
});
