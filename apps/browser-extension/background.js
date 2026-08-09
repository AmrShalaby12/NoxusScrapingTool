import {
  collectVisibleJobs,
  collectVisiblePeople,
  collectVisibleProfile,
  isRestricted,
  scrollForResults,
} from "./collectors.js";

const TASK_KEY = "noxusLinkedInCapture";

const COLLECTOR = {
  profile: { func: collectVisibleProfile, cards: "main", single: true },
  jobs: { func: collectVisibleJobs, cards: "[data-job-id], .job-card-container", single: false },
  people: { func: collectVisiblePeople, cards: 'main li a[href*="/in/"]', single: false },
};

async function readTask() {
  const stored = await chrome.storage.local.get(TASK_KEY);
  return stored[TASK_KEY] || null;
}

function sendStatus(task, state, message) {
  if (!task?.originTabId) return;
  chrome.tabs
    .sendMessage(task.originTabId, {
      type: "noxus-status",
      state,
      message,
      runId: task.runId,
      captureId: task.captureId,
    })
    .catch(() => {
      /* The dashboard tab may have navigated away; status is advisory only. */
    });
}

/**
 * Opens LinkedIn as a side tab immediately to the right of the Noxus tab, in
 * the same window and the same Chrome profile the operator is already using.
 * That is what makes "Continue with Google" a single click: the tab inherits
 * the browser session the operator already has, and Noxus never sees it.
 */
async function openSideTab(url, originTab) {
  const created = await chrome.tabs.create({
    url,
    active: true,
    windowId: originTab?.windowId,
    index: typeof originTab?.index === "number" ? originTab.index + 1 : undefined,
    openerTabId: originTab?.id,
  });
  if (originTab?.windowId) {
    await chrome.windows.update(originTab.windowId, { focused: true });
  }
  return created;
}

/** Resolves once the given tab has finished loading, or rejects on timeout. */
function waitForLoad(tabId, timeoutMs = 45_000) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      chrome.tabs.onUpdated.removeListener(listener);
      reject(new Error("The LinkedIn tab did not finish loading in time."));
    }, timeoutMs);
    function listener(updatedId, changeInfo) {
      if (updatedId === tabId && changeInfo.status === "complete") {
        clearTimeout(timer);
        chrome.tabs.onUpdated.removeListener(listener);
        resolve();
      }
    }
    chrome.tabs.onUpdated.addListener(listener);
    chrome.tabs.get(tabId).then((tab) => {
      if (tab?.status === "complete") {
        clearTimeout(timer);
        chrome.tabs.onUpdated.removeListener(listener);
        resolve();
      }
    }).catch(reject);
  });
}

async function tabExists(tabId) {
  if (typeof tabId !== "number") return false;
  try {
    await chrome.tabs.get(tabId);
    return true;
  } catch {
    return false;
  }
}

async function inject(tabId, func, args) {
  const [result] = await chrome.scripting.executeScript({ target: { tabId }, func, args });
  return result?.result;
}

async function start(task, originTab) {
  const record = {
    ...task,
    originTabId: originTab?.id,
    originWindowId: originTab?.windowId,
  };
  const existing = await readTask();
  if (existing && (await tabExists(existing.linkedInTabId))) {
    // Reuse the side tab already open rather than stacking up new ones.
    await chrome.tabs.update(existing.linkedInTabId, { url: task.loginUrl, active: true });
    record.linkedInTabId = existing.linkedInTabId;
  } else {
    const tab = await openSideTab(task.loginUrl, originTab);
    record.linkedInTabId = tab.id;
  }
  await chrome.storage.local.set({ [TASK_KEY]: record });
  sendStatus(
    record,
    "awaiting_login",
    "LinkedIn opened in a tab beside this one. Sign in there (Continue with Google works), then come back.",
  );
  return { tabId: record.linkedInTabId };
}

async function complete(task) {
  const active = await readTask();
  if (!active || active.captureId !== task.captureId) {
    throw new Error("No matching LinkedIn browser session is waiting.");
  }
  const targetUrl = active.targetUrl || active.profileUrl;
  const kind = COLLECTOR[active.captureKind] ? active.captureKind : "profile";
  const collector = COLLECTOR[kind];

  let tabId = active.linkedInTabId;
  if (!(await tabExists(tabId))) {
    const originTab = (await tabExists(active.originTabId))
      ? await chrome.tabs.get(active.originTabId)
      : undefined;
    tabId = (await openSideTab(targetUrl, originTab)).id;
    await chrome.storage.local.set({ [TASK_KEY]: { ...active, linkedInTabId: tabId } });
  } else {
    await chrome.tabs.update(tabId, { url: targetUrl, active: true });
  }
  sendStatus(active, "collecting", "Reading the visible results from the LinkedIn tab.");
  await waitForLoad(tabId);
  await new Promise((resolve) => setTimeout(resolve, 1500));

  if (await inject(tabId, isRestricted, [])) {
    await submit(active, [
      {
        source_url: targetUrl,
        final_url: targetUrl,
        collection_status: "access_limited",
        reason: "linkedin_access_restricted",
      },
    ]);
    return;
  }
  const limit = Math.max(1, Number(active.maxItems) || 1);
  if (!collector.single) {
    await inject(tabId, scrollForResults, [collector.cards, limit]);
  }
  const output = await inject(tabId, collector.func, collector.single ? [targetUrl] : [targetUrl, limit]);
  const records = Array.isArray(output) ? output : [output];
  if (!records.length || !records[0]) {
    throw new Error("No visible results could be read from the LinkedIn tab.");
  }
  await submit(active, records);
}

async function submit(task, records) {
  const response = await fetch(`${task.apiUrl}/browser-captures/${task.captureId}/complete`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Noxus-Capture-Token": task.captureToken,
    },
    body: JSON.stringify({ records }),
  });
  if (!response.ok) {
    const body = await response.text();
    throw new Error(body || `Noxus rejected the browser capture (${response.status}).`);
  }
  await chrome.storage.local.remove(TASK_KEY);
  sendStatus(task, "completed", `Run completed with ${records.length} visible result(s).`);
  if (await tabExists(task.originTabId)) {
    await chrome.tabs.update(task.originTabId, { active: true });
  }
}

async function cancel() {
  const task = await readTask();
  await chrome.storage.local.remove(TASK_KEY);
  if (task && (await tabExists(task.linkedInTabId))) {
    await chrome.tabs.remove(task.linkedInTabId);
  }
}

/** Tells the dashboard as soon as the side tab leaves the sign-in screens. */
chrome.tabs.onUpdated.addListener(async (tabId, changeInfo) => {
  if (changeInfo.status !== "complete" || !changeInfo.url) return;
  const task = await readTask();
  if (!task || task.linkedInTabId !== tabId) return;
  const url = changeInfo.url.toLowerCase();
  if (!url.includes("linkedin.com")) return;
  const onSignInScreen = ["/login", "/authwall", "/checkpoint", "/challenge", "/uas/"].some((path) =>
    url.includes(path),
  );
  if (!onSignInScreen) {
    sendStatus(task, "signed_in", "LinkedIn is signed in. Return to Noxus and collect the results.");
  }
});

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  const handlers = {
    "linkedin-start": () => start(message.task, sender.tab),
    "linkedin-complete": () => complete(message.task),
    "linkedin-cancel": () => cancel(),
  };
  const handler = handlers[message.type];
  if (!handler) return undefined;
  handler()
    .then((data) => sendResponse({ ok: true, ...(data || {}) }))
    .catch(async (error) => {
      const task = await readTask();
      if (task) sendStatus(task, "failed", error.message);
      sendResponse({ ok: false, message: error.message });
    });
  return true;
});
