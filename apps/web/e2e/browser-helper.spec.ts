import path from "node:path";
import { chromium, expect, test, type BrowserContext } from "@playwright/test";

/**
 * Verifies the Noxus Browser Helper opens LinkedIn as a tab beside the Noxus
 * tab, in the same window and the same Chrome profile, instead of a separate
 * browser. It never contacts LinkedIn: the task points at a local URL, because
 * what is under test is where the tab lands, not what the page contains.
 */

const EXTENSION = path.resolve(__dirname, "../../browser-extension");
const DASHBOARD = process.env.PLAYWRIGHT_BASE_URL || "http://127.0.0.1:3000";

type ChromeTab = { id: number; index: number; windowId: number; url: string };

let context: BrowserContext;

test.beforeAll(async () => {
  context = await chromium.launchPersistentContext("", {
    channel: "chromium",
    args: [
      `--disable-extensions-except=${EXTENSION}`,
      `--load-extension=${EXTENSION}`,
    ],
  });
});

test.afterAll(async () => {
  await context?.close();
});

async function worker() {
  return context.serviceWorkers()[0] || (await context.waitForEvent("serviceworker"));
}

async function tabs(): Promise<ChromeTab[]> {
  const serviceWorker = await worker();
  return serviceWorker.evaluate(() =>
    // @ts-expect-error chrome is only defined inside the extension worker.
    chrome.tabs
      .query({})
      .then((all: ChromeTab[]) =>
        all.map(({ id, index, windowId, url }) => ({ id, index, windowId, url })),
      ),
  );
}

function startTask(page: import("@playwright/test").Page, loginUrl: string) {
  return page.evaluate((url) => {
    window.postMessage(
      {
        source: "noxus-dashboard",
        type: "linkedin-start",
        task: {
          apiUrl: "http://127.0.0.1:8000/api/v1",
          runId: "test-run",
          captureId: "test-capture",
          captureToken: "test-token",
          captureKind: "jobs",
          targetUrl: url,
          profileUrl: url,
          maxItems: 5,
          loginUrl: url,
        },
      },
      window.location.origin,
    );
  }, loginUrl);
}

test("the helper answers a ping so the dashboard knows it is installed", async () => {
  const page = await context.newPage();
  await page.goto(`${DASHBOARD}/login`);
  const ready = await page.evaluate(
    () =>
      new Promise<boolean>((resolve) => {
        const timer = setTimeout(() => resolve(false), 3000);
        window.addEventListener("message", (event: MessageEvent) => {
          if (
            event.data?.source === "noxus-browser-helper" &&
            event.data?.type === "linkedin-helper-ready"
          ) {
            clearTimeout(timer);
            resolve(true);
          }
        });
        window.postMessage(
          { source: "noxus-dashboard", type: "linkedin-ping" },
          window.location.origin,
        );
      }),
  );
  expect(ready).toBe(true);
  await page.close();
});

test("LinkedIn opens in the same window, immediately beside the Noxus tab", async () => {
  const page = await context.newPage();
  await page.goto(`${DASHBOARD}/search`);
  const before = await tabs();
  const dashboardTab = before.find((tab) => tab.url.includes("/search"));
  expect(dashboardTab, "the dashboard tab should exist").toBeTruthy();

  await startTask(page, `${DASHBOARD}/login?linkedin-stand-in=1`);
  await expect.poll(async () => (await tabs()).length).toBe(before.length + 1);

  const after = await tabs();
  const opened = after.find((tab) => tab.url.includes("linkedin-stand-in"));
  expect(opened, "the helper should have opened a tab").toBeTruthy();
  // Same window, not a separate browser, and directly to the right.
  expect(opened!.windowId).toBe(dashboardTab!.windowId);
  expect(opened!.index).toBe(dashboardTab!.index + 1);
  await page.close();
});

test("a second search reuses the side tab instead of stacking new ones", async () => {
  const page = await context.newPage();
  await page.goto(`${DASHBOARD}/search`);
  await startTask(page, `${DASHBOARD}/login?first=1`);
  await expect.poll(async () => (await tabs()).some((tab) => tab.url.includes("first=1"))).toBe(
    true,
  );
  const afterFirst = (await tabs()).length;

  await startTask(page, `${DASHBOARD}/login?second=1`);
  await expect
    .poll(async () => (await tabs()).some((tab) => tab.url.includes("second=1")))
    .toBe(true);
  expect((await tabs()).length).toBe(afterFirst);
  await page.close();
});
