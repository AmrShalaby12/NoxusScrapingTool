/**
 * Page bridge. The Noxus dashboard cannot talk to the extension directly, so it
 * posts a window message and this content script relays it to the service
 * worker, then relays the worker's status updates back to the page.
 */
const ALLOWED = ["linkedin-start", "linkedin-complete", "linkedin-cancel"];

function announce() {
  window.postMessage(
    { source: "noxus-browser-helper", type: "linkedin-helper-ready" },
    window.location.origin,
  );
}

window.addEventListener("message", (event) => {
  if (event.source !== window || event.data?.source !== "noxus-dashboard") return;
  const { type, task } = event.data;
  if (type === "linkedin-ping") {
    announce();
    return;
  }
  if (!ALLOWED.includes(type)) return;
  chrome.runtime.sendMessage({ type, task }, (response) => {
    window.postMessage(
      {
        source: "noxus-browser-helper",
        type: response?.ok ? `${type}-accepted` : `${type}-failed`,
        message: response?.message || chrome.runtime.lastError?.message || "",
      },
      window.location.origin,
    );
  });
});

chrome.runtime.onMessage.addListener((message) => {
  if (message.type !== "noxus-status") return;
  window.postMessage(
    {
      source: "noxus-browser-helper",
      type: "linkedin-status",
      state: message.state,
      message: message.message,
      runId: message.runId,
      captureId: message.captureId,
    },
    window.location.origin,
  );
});

// Lets the dashboard detect that the helper is installed before offering the
// flow. The dashboard also pings once it mounts, in case it missed this.
announce();
document.addEventListener("DOMContentLoaded", announce);
