import { test, expect } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { setup } from "./fixture.mjs";
import { EMAIL_A, PASSWORD } from "../../frontend/checks/p05-browser-fixture.mjs";

// Presentation checks use the real built UI with synthetic HTTP responses.
// Durable greeting routing and access are covered by real PostgreSQL API tests.
let env;
test.beforeEach(async ({ page, context }) => {
  env = await setup(page, context);
  await page.addInitScript(() => {
    window.__copiedResponse = null;
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: {
      writeText: async value => { window.__copiedResponse = value; }
    } });
  });
  await page.goto(`${env.origin}/signin`);
  await page.getByLabel("Email address").fill(EMAIL_A);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByTestId("password-auth-submit").click();
  await expect(page.getByRole("button", { name: "Quick switch", exact: true })).toBeVisible();
});
test.afterEach(async () => {
  if (!env) return;
  await env.close(); expect(env.failures).toEqual([]); expect(env.external).toEqual([]);
});
const submit = async (page, question) => {
  await page.getByLabel("Ask AQUA about your financial data", { exact: true }).fill(question);
  await page.getByRole("button", { name: "Send message", exact: true }).click();
  const answer = page.locator("[data-answer-complete]").last();
  await expect(answer).toBeVisible(); return answer;
};
const noOverflow = async page => expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
const readable = async locator => {
  await locator.scrollIntoViewIfNeeded();
  await expect.poll(() => locator.evaluate(node => {
    const rect = node.getBoundingClientRect(), x = rect.left + rect.width / 2, y = rect.top + Math.min(rect.height / 2, 20);
    const top = document.elementFromPoint(x, y);
    return Boolean(top && (node === top || node.contains(top)));
  })).toBe(true);
};
const attachLayout = async (page, info, stage) => info.attach(`layout-${stage}`, { body: JSON.stringify(await page.evaluate(() => Object.fromEntries([
  ".opal-main", ".chat-route", ".visual-workspace", ".opal-chat", ".workspace-history-controls", ".conversation", ".conversation__scroll", ".conversation__messages", ".opal-composer-wrap"
].map(selector => { const node = document.querySelector(selector), rect = node?.getBoundingClientRect(), style = node && getComputedStyle(node); return [selector, node ? { x: rect.x, y: rect.y, width: rect.width, height: rect.height, scrollHeight: node.scrollHeight, clientHeight: node.clientHeight, scrollTop: node.scrollTop, display: style.display, flex: style.flex, overflowY: style.overflowY } : null]; }))), null, 2), contentType: "application/json" });
const contrastSamples = page => page.locator(".message").evaluateAll(messages => {
  const rgba = value => { const values = value.match(/[\d.]+/g)?.map(Number); if (!values || values.length < 3) throw Error("unmeasurable_color"); return [...values.slice(0, 3), values[3] ?? 1]; };
  const over = (top, bottom) => top.slice(0, 3).map((channel, index) => channel * top[3] + bottom[index] * (1 - top[3]));
  const luminance = color => color.slice(0, 3).map(channel => channel / 255).map(channel => channel <= .04045 ? channel / 12.92 : ((channel + .055) / 1.055) ** 2.4).reduce((sum, channel, index) => sum + channel * [.2126, .7152, .0722][index], 0);
  const nodes = messages.flatMap(message => [...message.querySelectorAll(".markdown-response p, .status-mark, .answered-by, .message__bubble--user p, td, th, button, dt, dd")]);
  nodes.push(document.querySelector('.opal-composer textarea'));
  return nodes.filter(node => node && node.getClientRects().length && (node.matches('textarea') || node.textContent.trim())).map(node => {
    const chain = []; for (let ancestor = node; ancestor; ancestor = ancestor.parentElement) chain.unshift(ancestor);
    let background = [255, 255, 255]; for (const ancestor of chain) background = over(rgba(getComputedStyle(ancestor).backgroundColor), background);
    const placeholder = node.matches('textarea'), style = getComputedStyle(node, placeholder ? '::placeholder' : null), foreground = over(rgba(style.color), background), a = luminance(foreground), b = luminance(background);
    return { element: node.tagName + (placeholder ? '::placeholder' : ''), className: node.className, ratio: (Math.max(a, b) + .05) / (Math.min(a, b) + .05), fontSize: parseFloat(style.fontSize) };
  });
});

test("greeting is readable prose with a compact user bubble and no SQL or analytical tools", async ({ page }, info) => {
  env.fixture.queryMessage = "Hi! What would you like to work on?\n\nI can help you explore your connected data, compare results, or work through a calculation.";
  env.fixture.querySql = "SELECT 'PRIVATE_GREETING_QUERY' AS greeting";
  const answer = await submit(page, "hello");
  await expect(answer.getByText("Hi! What would you like to work on?", { exact: true })).toBeVisible();
  await expect(answer.locator("table, dl, details")).toHaveCount(0);
  await expect(answer.getByRole("button", { name: /Copy table|Download CSV|precision|Show visuals|Understand this result/ })).toHaveCount(0);
  await expect(page.getByText("PRIVATE_GREETING_QUERY", { exact: false })).toHaveCount(0);
  const sizes = await page.evaluate(() => {
    const user = document.querySelector(".message__bubble--user"), assistant = document.querySelector(".message__bubble--aqua");
    return { user: user.getBoundingClientRect().width, assistant: assistant.getBoundingClientRect().width,
      background: getComputedStyle(assistant).backgroundColor, border: getComputedStyle(assistant).borderTopWidth };
  });
  expect(sizes.user).toBeLessThan(sizes.assistant / 2); expect(sizes.background).toBe("rgba(0, 0, 0, 0)"); expect(sizes.border).toBe("0px");
  const copy = answer.getByRole("button", { name: "Copy response", exact: true });
  await copy.focus(); await expect(copy).toBeFocused(); await page.keyboard.press("Enter");
  await expect(answer.getByRole("status")).toContainText("Response copied");
  expect(await page.evaluate(() => window.__copiedResponse)).toBe(env.fixture.queryMessage);
  await attachLayout(page, info, "greeting-before-scroll");
  await readable(answer.locator(".markdown-response p").last());
  await noOverflow(page); await page.screenshot({ path: info.outputPath("greeting-after.png"), fullPage: true });
  await page.reload(); await expect(page.getByRole("button", { name: "Quick switch", exact: true })).toBeVisible();
  if (!await page.getByRole("button", { name: "hello", exact: true }).isVisible()) await page.getByRole("button", { name: "Open navigation", exact: true }).click();
  await page.getByRole("button", { name: "hello", exact: true }).click();
  await expect(page.getByText("Hi! What would you like to work on?", { exact: true })).toBeVisible();
  await expect(page.getByText("PRIVATE_GREETING_QUERY", { exact: false })).toHaveCount(0);
});

test("data controls work by keyboard and preserve source precision in safe exports", async ({ page }, info) => {
  env.fixture.queryMessage = "**Two categories returned.**\n\nNorth has the larger amount. The figures below keep their original precision when copied or downloaded.";
  env.fixture.querySql = "SELECT secret_amount FROM PRIVATE_ANALYTICAL_QUERY";
  env.fixture.queryTables = [{ id: "result", title: "Amount by category", columns: [{ key: "label", label: "Category", type: "string" }, { key: "amount", label: "Amount", type: "number" }],
    rows: [{ label: "North", amount: 240.1244 }, { label: "=SUM(1,1)", amount: -9.5555 }] }];
  const answer = await submit(page, "Compare the two categories");
  await expect(answer.locator("table")).toBeVisible(); await expect(answer.getByText("240.12", { exact: true })).toBeVisible();
  await expect(page.getByText("PRIVATE_ANALYTICAL_QUERY", { exact: false })).toHaveCount(0);
  await expect(answer.getByRole("button", { name: "Show visuals" })).toHaveCount(0);
  const precision = answer.getByRole("button", { name: "Show full precision", exact: true });
  await precision.focus(); await page.keyboard.press("Space"); await expect(answer.getByText("240.1244", { exact: true })).toBeVisible();
  await answer.getByRole("button", { name: "Sort by Amount", exact: true }).focus(); await page.keyboard.press("Enter");
  await expect(answer.locator("tbody tr").first()).toContainText("-9.5555");
  const copy = answer.getByRole("button", { name: "Copy table", exact: true });
  await copy.focus(); await page.keyboard.press("Enter");
  const copied = await page.evaluate(() => window.__copiedResponse);
  expect(copied).toContain("240.1244"); expect(copied).toContain("'=SUM(1,1)"); expect(copied).not.toContain("PRIVATE_ANALYTICAL_QUERY");
  const downloaded = page.waitForEvent("download"); await answer.getByRole("button", { name: "Download CSV", exact: true }).click();
  const download = await downloaded, csv = await readFile(await download.path(), "utf8");
  expect(csv).toContain('"240.1244"'); expect(csv).toContain("'=SUM(1,1)"); expect(csv).not.toContain("PRIVATE_ANALYTICAL_QUERY");
  await readable(answer.locator("tbody td").last());
  await noOverflow(page); await page.screenshot({ path: info.outputPath("data-after.png"), fullPage: true });
  const measurements = [];
  for (const theme of ["opal", "light"]) for (const contrast of ["standard", "increased"]) {
    await page.locator(".opal-workspace").evaluate((node, values) => { node.dataset.theme = values.theme; node.dataset.contrast = values.contrast; }, { theme, contrast });
    // Theme controls have a short color transition. Measure the settled
    // presentation without reducing the threshold or hiding permanent failures.
    await expect.poll(async () => Math.min(...(await contrastSamples(page)).map(sample => sample.ratio)), { timeout: 2000 }).toBeGreaterThanOrEqual(4.5);
    const samples = await contrastSamples(page); measurements.push({ theme, contrast, samples });
    for (const sample of samples) expect(sample.ratio, `${theme}/${contrast} ${sample.element}.${sample.className}`).toBeGreaterThanOrEqual(4.5);
    await noOverflow(page);
    await page.screenshot({ path: info.outputPath(`data-${theme}-${contrast}.png`), fullPage: true });
  }
  await info.attach("measured-text-contrast", { body: JSON.stringify(measurements, null, 2), contentType: "application/json" });
});

test("single values stay legible at small width and text scaling without export clutter", async ({ page }, info) => {
  env.fixture.queryMessage = "There are 72 matching records.";
  env.fixture.queryTables = [{ id: "result", title: "Matching records", columns: [{ key: "count", label: "Count", type: "number" }], rows: [{ count: 72 }] }];
  const answer = await submit(page, "How many matching records are there?");
  await expect(answer.locator("dl")).toContainText("72"); await expect(answer.locator("table")).toHaveCount(0);
  await expect(answer.getByRole("button", { name: /Copy table|Download CSV|precision|Show visuals/ })).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 844 }); await noOverflow(page);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.locator(".opal-workspace").evaluate(node => node.style.setProperty("--pref-text-scale", "2"));
  await noOverflow(page); await expect(answer.locator("dl")).toBeVisible();
  expect(await answer.locator("dt").evaluate(node => parseFloat(getComputedStyle(node).fontSize))).toBeGreaterThanOrEqual(28);
  await attachLayout(page, info, "scaled-before-scroll");
  await readable(answer.locator("dd"));
  expect(await page.locator(".opal-chat").evaluate(node => getComputedStyle(node).gridRowStart)).toBe("1");
  await page.screenshot({ path: info.outputPath("scalar-mobile-scaled-after.png"), fullPage: true });
  const draft = page.getByLabel("Ask AQUA about your financial data", { exact: true });
  const geometry = await draft.evaluate(node => {
    const style = getComputedStyle(node);
    return { font: parseFloat(style.fontSize), line: parseFloat(style.lineHeight), height: node.clientHeight };
  });
  expect(geometry.font).toBeGreaterThanOrEqual(32);
  expect(geometry.line).toBeGreaterThanOrEqual(geometry.font * 1.5);
  expect(geometry.height + 1).toBeGreaterThanOrEqual(geometry.line * 2);
  await draft.fill("Review the totals.\nKeep each period separate.\nExplain the difference.");
  await readable(draft);
  await draft.press("ControlOrMeta+End");
  await expect.poll(() => draft.evaluate(node => node.scrollTop + node.clientHeight >= node.scrollHeight - 2)).toBe(true);
  const send = page.getByRole("button", { name: "Send message", exact: true });
  await readable(send); await expect(send).toBeEnabled();
  await noOverflow(page); await page.screenshot({ path: info.outputPath("composer-mobile-scaled-multiline.png"), fullPage: true });
  await send.click();
  await expect(page.locator("[data-answer-complete]")).toHaveCount(2);
  expect(env.fixture.queryCount()).toBe(2);
  await readable(page.locator("[data-answer-complete]").last().locator("dd"));
});

test("saved precision preferences remove a stale source-format mode without losing date formatting", async ({ page }) => {
  env.fixture.queryMessage = "One dated amount returned.";
  env.fixture.queryTables = [{ id: "result", title: "Dated amount", columns: [{ key: "date", label: "Date", type: "date" }, { key: "amount", label: "Amount", type: "number" }],
    rows: [{ date: "2026-11-30", amount: 1.2345 }] }];
  const answer = await submit(page, "Show the dated amount");
  await expect(answer.getByText("Nov 30, 2026", { exact: true })).toBeVisible();
  await answer.getByRole("button", { name: "Show full precision", exact: true }).click();
  await expect(answer.getByText("2026-11-30", { exact: true })).toBeVisible();
  if (!await page.getByRole("button", { name: "Account menu", exact: true }).isVisible()) await page.getByRole("button", { name: "Open navigation", exact: true }).click();
  await page.getByRole("button", { name: "Account menu", exact: true }).click();
  await page.getByRole("menuitem", { name: "Settings", exact: true }).click();
  await page.getByLabel("Search settings", { exact: true }).fill("Number precision");
  await page.getByLabel("Number precision", { exact: true }).selectOption("6");
  await page.getByRole("button", { name: "Save changes", exact: true }).click();
  await expect(page.getByText("Account preferences saved.", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Back to workspace", exact: true }).click();
  await expect(answer.getByRole("button", { name: /Show full precision|Use display precision/ })).toHaveCount(0);
  await expect(answer.getByText("Nov 30, 2026", { exact: true })).toBeVisible();
  await expect(answer.getByText("1.2345", { exact: true })).toBeVisible();
  expect(env.fixture.queryCount()).toBe(1);
});

test("a requested pie chart renders inside the answer with its table, legend and no SQL", async ({ page }, info) => {
  env.fixture.queryMessage = "Here is **Total amount** by Category as a pie chart, 3 slices.";
  env.fixture.querySql = "SELECT category FROM PRIVATE_PIE_QUERY";
  env.fixture.queryTables = [{ id: "result", title: "Category totals", columns: [{ key: "category", label: "Category", type: "string" },
    { key: "total_amount", label: "Total amount", type: "currency", currency: "CZK", fractionDigits: 2 }],
    rows: [{ category: "A", total_amount: 1000 }, { category: "B", total_amount: 7000 }, { category: "C", total_amount: 2000 }] }];
  env.fixture.queryPresentation = { version: 1, intent: "explicit", default_view: "chart", reason: "requested_visual", charts: [{
    id: "result-chart", type: "pie", title: "Total amount by Category", tableId: "result",
    x: { keys: ["category"], kind: "category", timezone: null, calendar_parts: [] },
    series: [{ key: "total_amount", label: "Total amount", unit: "CZK" }], row_indices: [1, 2, 0], missing: "gap", reduction: "none",
    input_rows: 3, output_points: 3, downsampled: false, compatibility_key: "b".repeat(64), approximate: false }] };
  const answer = await submit(page, "yes now make me a pi chart of this data.");
  const chart = answer.locator(".plotly-chart");
  await expect(chart).toHaveAttribute("data-chart-status", "ready");
  await expect(chart.locator("g.slice")).toHaveCount(3);
  await expect(chart.locator(".legendtext")).toHaveCount(3);
  await expect(chart.locator(".plotly-chart__canvas")).toHaveAttribute("aria-label", "Total amount by Category. 3 categories: B 70%, C 20%, A 10%.");
  await expect(chart.getByRole("button", { name: "Zoom" })).toHaveCount(0);
  await expect(answer.locator("table")).toBeVisible();
  await expect(answer.getByRole("button", { name: "Copy table", exact: true })).toBeVisible();
  await expect(answer.getByRole("button", { name: "Show visuals" })).toHaveCount(0);
  await expect(page.locator(".visual-pane")).toHaveCount(0);
  await expect(page.getByText("PRIVATE_PIE_QUERY", { exact: false })).toHaveCount(0);
  await noOverflow(page);
  await page.screenshot({ path: info.outputPath("pie-inline.png"), fullPage: true });
  await page.reload();
  await expect(page.getByRole("button", { name: "Quick switch", exact: true })).toBeVisible();
  const saved = page.getByRole("button", { name: /yes now make me a pi/ }).first();
  if (!await saved.isVisible()) await page.getByRole("button", { name: "Open navigation", exact: true }).click();
  await saved.click();
  await expect(page.locator(".plotly-chart g.slice")).toHaveCount(3);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect(page.locator(".plotly-chart")).toHaveAttribute("data-chart-status", "ready");
  await noOverflow(page);
});
