/**
 * Page collectors.
 *
 * Each function is injected into the operator's own LinkedIn tab by
 * `chrome.scripting.executeScript`, so it must be fully self-contained: it can
 * close over nothing and receives everything through its arguments. Each one
 * reads only what is already rendered on screen and stops with `access_limited`
 * when LinkedIn shows a sign-in wall, checkpoint, or CAPTCHA.
 */

export function isRestricted() {
  const path = location.pathname.toLowerCase();
  if (["/authwall", "/login", "/checkpoint", "/challenge", "/uas/login"].some((item) => path.includes(item))) {
    return true;
  }
  return [
    ...document.querySelectorAll(
      'form[action*="login"], [data-test-id="authwall-form"], #captcha-internal, iframe[src*="captcha"]',
    ),
  ].some((node) => {
    const style = getComputedStyle(node);
    return style.display !== "none" && style.visibility !== "hidden" && node.getClientRects().length > 0;
  });
}

/** Scrolls the result list until enough cards render or growth stops. */
export async function scrollForResults(cardSelector, limit) {
  const count = () => document.querySelectorAll(cardSelector).length;
  let previous = -1;
  for (let pass = 0; pass < 14 && count() < limit && count() !== previous; pass += 1) {
    previous = count();
    window.scrollTo(0, document.body.scrollHeight);
    const list = document.querySelector(".jobs-search-results-list, .scaffold-finite-scroll__content");
    if (list) list.scrollTop = list.scrollHeight;
    await new Promise((resolve) => setTimeout(resolve, 900));
  }
  window.scrollTo(0, 0);
  return count();
}

export function collectVisibleProfile(sourceUrl) {
  const cleanText = (value) => (value || "").replace(/\s+/g, " ").trim();
  const main = document.querySelector("main") || document.body;
  const section = (names) =>
    [...main.querySelectorAll("section")].find((node) => {
      const heading = cleanText(node.querySelector("h1,h2,h3")?.innerText).toLowerCase();
      return names.some((name) => heading === name || heading.includes(name));
    });
  const items = (node) =>
    node
      ? [...node.querySelectorAll("li")]
          .map((item) => cleanText(item.innerText))
          .filter(Boolean)
          .slice(0, 100)
      : [];
  const first = (selector) => cleanText(main.querySelector(selector)?.innerText);
  return {
    source_url: sourceUrl,
    final_url: location.href,
    collection_status: "collected_visible_content",
    full_name: first("h1"),
    headline: first('.text-body-medium, [data-view-name*="profile-top-card"] h2'),
    location: first('.text-body-small.inline, [data-view-name*="profile-top-card"] .text-body-small'),
    about: cleanText(section(["about", "summary"])?.innerText),
    experience: items(section(["experience"])),
    education: items(section(["education"])),
    skills: items(section(["skills"])),
    captured_at: new Date().toISOString(),
  };
}

export function collectVisibleJobs(sourceUrl, limit) {
  const clean = (value) => (value || "").replace(/\s+/g, " ").trim();
  const text = (node, selector) => clean(node.querySelector(selector)?.innerText);
  const cards = [
    ...document.querySelectorAll(
      '[data-job-id], .job-card-container, .jobs-search-results__list-item, [data-view-name*="job-card"]',
    ),
  ];
  const seen = new Set();
  return cards
    .map((card) => {
      const link = card.querySelector('a[href*="/jobs/view"], a[href*="/jobs/collections"]');
      const url = (link?.href || "").split("?")[0];
      if (!url || seen.has(url)) return null;
      seen.add(url);
      const body = clean(card.innerText);
      const lines = (card.innerText || "").split("\n").map(clean).filter(Boolean);
      const unique = [...new Set(lines)];
      return {
        source_url: sourceUrl,
        collection_status: "collected_visible_content",
        job_id: card.getAttribute("data-job-id") || url.split("/").filter(Boolean).pop() || "",
        job_url: url,
        title: text(card, '.job-card-list__title, .job-card-container__link, strong') || unique[0] || "",
        company:
          text(card, '.job-card-container__primary-description, .artdeco-entity-lockup__subtitle, [class*="subtitle"]') ||
          unique[1] ||
          "",
        location:
          text(card, '.job-card-container__metadata-item, .artdeco-entity-lockup__caption, [class*="caption"]') ||
          unique[2] ||
          "",
        posted: (body.match(/\b\d+\s+(minute|hour|day|week|month)s?\s+ago\b/i) || [""])[0],
        easy_apply: /easy apply/i.test(body),
        promoted: /promoted/i.test(body),
        visible_text: body,
        captured_at: new Date().toISOString(),
      };
    })
    .filter(Boolean)
    .slice(0, limit);
}

export function collectVisiblePeople(sourceUrl, limit) {
  const clean = (value) => (value || "").replace(/\s+/g, " ").trim();
  const cards = [
    ...document.querySelectorAll('main li, main [data-view-name*="search-entity-result"]'),
  ];
  const seen = new Set();
  return cards
    .map((card) => {
      const link = card.querySelector('a[href*="/in/"]');
      const url = (link?.href || "").split("?")[0];
      if (!url || seen.has(url)) return null;
      seen.add(url);
      const body = clean(card.innerText);
      const lines = [...new Set((card.innerText || "").split("\n").map(clean).filter(Boolean))];
      const name = clean(card.querySelector('span[aria-hidden="true"]')?.innerText) || lines[0] || "";
      const degree = (body.match(/\b(1st|2nd|3rd\+?)\b/) || [""])[0];
      const rest = lines.filter((line) => line !== name && line !== degree && !/^(1st|2nd|3rd)/.test(line));
      return {
        source_url: sourceUrl,
        collection_status: "collected_visible_content",
        profile_url: url,
        full_name: name,
        headline: rest[0] || "",
        location: rest[1] || "",
        connection_degree: degree,
        visible_text: body,
        captured_at: new Date().toISOString(),
      };
    })
    .filter(Boolean)
    .slice(0, limit);
}
