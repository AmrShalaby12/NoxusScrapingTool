import { expect, test, type Page } from "@playwright/test";

const API = process.env.PLAYWRIGHT_API_URL || "http://127.0.0.1:8000/api/v1";

test.setTimeout(60_000);

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Email").fill("admin@noxus.local");
  await page.getByLabel("Password").fill("ChangeMe123!");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL("**/dashboard");
}

/** Calls the API with the session the dashboard just stored. */
async function call(page: Page, path: string, init: RequestInit = {}) {
  return page.evaluate(
    async ([url, options]) => {
      const stored = JSON.parse(localStorage.getItem("noxus_session") || "{}");
      const response = await fetch(url as string, {
        ...(options as RequestInit),
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${stored.access}`,
          "X-Organization-ID": stored.organization,
        },
      });
      return { status: response.status, body: await response.json() };
    },
    [`${API}${path}`, init] as const,
  );
}

test("a list can be created, imported into, and refreshed through the queue", async ({
  page,
}) => {
  await signIn(page);

  const stamp = Date.now();
  const created = await call(page, "/contact-lists", {
    method: "POST",
    body: JSON.stringify({
      name: `E2E list ${stamp}`,
      legal_basis: "End-to-end test fixture for the refresh queue.",
      retention_days: 30,
    }),
  });
  expect(created.status, JSON.stringify(created.body)).toBe(201);
  const listId = created.body.id;

  // Duplicate and malformed rows are handled by the import, not the caller.
  const imported = await call(page, `/contact-lists/${listId}/import`, {
    method: "POST",
    body: JSON.stringify({
      records: [
        {
          profile_url: `https://www.linkedin.com/in/e2e-${stamp}`,
          data: { full_name: "Old Name", headline: "Old headline" },
        },
        { profile_url: `https://LINKEDIN.com/in/E2E-${stamp}/?trk=dupe` },
        { profile_url: "not-a-linkedin-url" },
      ],
    }),
  });
  expect(imported.body.created).toBe(1);
  expect(imported.body.rejected_count).toBe(2);

  await page.goto("/refresh");
  await page.getByRole("button", { name: "Paste LinkedIn links" }).first().click();
  await page.getByLabel("LinkedIn profile links").fill(
    `https://www.linkedin.com/in/e2e-paste-${stamp}`,
  );
  await expect(page.getByRole("button", { name: "Add 1 links" })).toBeVisible();

  const run = await call(page, "/refresh-runs", {
    method: "POST",
    body: JSON.stringify({
      name: `E2E refresh ${stamp}`,
      contact_list_id: listId,
      min_seconds_between_profiles: 5,
    }),
  });
  expect(run.status, JSON.stringify(run.body)).toBe(201);

  await page.goto(`/refresh/${run.body.id}`);
  await expect(page.getByRole("heading", { name: `E2E refresh ${stamp}` })).toBeVisible({
    timeout: 15_000,
  });
  await expect(page.getByText("of 1", { exact: false }).first()).toBeVisible();
  await expect(page.getByText("Nothing has changed yet in this pass.")).toBeVisible();
  // Without the helper the console says so and does not offer to start.
  await expect(page.getByText(/Local browser collection/)).toBeVisible();
  await expect(page.getByRole("button", { name: /Refresh next contact/ })).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "Set up LinkedIn session" }),
  ).toBeVisible();

  // Drive one queue step through the API the way the helper would.
  const claimed = await call(page, `/refresh-runs/${run.body.id}/next`, {
    method: "POST",
    body: "{}",
  });
  expect(claimed.body.status).toBe("ready");
  const capture = claimed.body.capture;

  const completed = await page.evaluate(
    async ([url, token, target]) => {
      const response = await fetch(url as string, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Noxus-Capture-Token": token as string,
        },
        body: JSON.stringify({
          records: [
            {
              source_url: target,
              collection_status: "collected_visible_content",
              full_name: "New Name",
              headline: "New headline",
            },
          ],
        }),
      });
      return { status: response.status, body: await response.json() };
    },
    [
      `${API}/browser-captures/${capture.capture_id}/complete`,
      capture.capture_token,
      capture.target_url,
    ] as const,
  );
  expect(completed.status, JSON.stringify(completed.body)).toBe(200);
  expect(completed.body.status).toBe("updated");
  expect(completed.body.changed_fields.sort()).toEqual(["full_name", "headline"]);

  await page.reload();
  await expect(page.getByText("full_name")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("Old Name")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("New Name")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("completed").first()).toBeVisible();
});

test("the data refresh page lists lists and queues", async ({ page }) => {
  await signIn(page);
  await page.goto("/refresh");
  await expect(page.getByRole("heading", { name: "Data refresh" })).toBeVisible();
  await expect(page.getByRole("button", { name: "New list" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Refresh queues" })).toBeVisible();

  await page.getByRole("button", { name: "New list" }).click();
  await expect(page.getByText("Legal basis")).toBeVisible();
  // The list cannot be created without a name; the basis is validated server-side.
  await expect(page.getByRole("button", { name: "Create list" })).toBeDisabled();
});
