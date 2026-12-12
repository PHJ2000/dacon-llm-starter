import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const workbook = fileURLToPath(new URL("../data/test.xlsx", import.meta.url));

export async function journey(url, width, sample) {
  const offline = url.startsWith("file:");
  if (!offline && new URL(url).hostname !== "127.0.0.1")
    throw Error("로컬 주소만 시험합니다.");
  const browser = await chromium.launch({
    channel: process.env.PLAYWRIGHT_CHANNEL || undefined,
  });
  const context = await browser.newContext({
    viewport: { width, height: 860 },
    acceptDownloads: true,
    locale: "ko-KR",
  });
  const page = await context.newPage();
  page.setDefaultTimeout(6000);
  const issues = [];
  page.on("console", (m) => {
    if (m.type() === "error" && !m.text().includes("400"))
      issues.push(m.text().slice(0, 150));
  });
  page.on("pageerror", (e) => issues.push(e.message));
  const requests = [];
  await page.route("**/*", async (route) => {
    const u = route.request().url();
    if (
      (offline && u === url) ||
      (!offline && new URL(u).origin === new URL(url).origin)
    ) {
      requests.push(u);
      await route.continue();
    } else {
      issues.push("Unexpected network request");
      await route.abort();
    }
  });
  const click = (s) => page.click(s);
  const val = (s) => page.locator(s).innerText();
  const wait = async (s, expected) =>
    page.waitForFunction(
      ([sel, v]) => document.querySelector(sel)?.textContent === v,
      [s, expected],
    );
  const open = async (name, content, button = "#open") => {
    await click(button);
    await page.locator("#pick-file").setInputFiles({
      name,
      mimeType: "application/octet-stream",
      buffer: Buffer.from(content),
    });
  };
  const get = async (s) => {
    const [d] = await Promise.all([page.waitForEvent("download"), click(s)]);
    return readFile(await d.path(), "utf8");
  };
  const board = () => page.waitForSelector("#workbench:not([hidden])");
  const closed = () => page.waitForSelector("dialog", { state: "hidden" });
  try {
    await page.goto(url);
    await board();
    assert.equal(await val("#counter"), "36");
    assert.match(await val("#metrics"), /94\.4%/);
    await click("[data-pick=improved]");
    await wait("#counter", "13");
    await click("#swap");
    await wait("#counter", "1");
    await click("#swap");
    await click("[data-pick=wrong]");
    await wait("#counter", "2");
    await click("#rows [data-article]");
    await page.check("input[value=hold]");
    await page.fill("textarea", "=검수 테스트");
    await click("#decide");
    await page.waitForSelector("#decision");
    assert.match(await val(".detail-head"), /A027/);
    await page.check("input[value=yes]");
    await click("#decide");
    await closed();
    assert.match(await val("#review-count"), /2 \/ 36/);
    assert.match(await val("#metrics"), /94\.4%/);
    await click("#export");
    assert(await page.isDisabled("#clips"));
    await page.check("#include-text");
    const clips = await get("#clips");
    assert.match(clips, /중소 부품사/);
    assert.doesNotMatch(clips, /스마트 공장|A027|검수 테스트|<script/i);
    await page.uncheck("#include-text");
    const rows = await get("#export-csv");
    assert.equal(rows.trim().split("\n").length, 3);
    assert.ok(rows.includes("'=검수 테스트"));
    assert.ok(!rows.includes("스마트 공장"));
    assert.match(await get("#export-summary"), /"accuracy","precision"/);
    const backup = await get("#backup");
    assert.equal(JSON.parse(backup).reviews.length, 2);
    assert.equal(JSON.parse(backup).result.text, false);
    await closed();
    await page.reload();
    await board();
    assert.match(await val("#review-count"), /0 \/ 36/);
    await open("backup.json", backup);
    await closed();
    assert.match(await val("#review-count"), /2 \/ 36/);
    await page.selectOption("#scope", "hold");
    await wait("#counter", "1");
    await click("#rows [data-article]");
    assert.equal(await page.locator("textarea").inputValue(), "=검수 테스트");
    assert.match(await val(".story"), /원문 없이/);
    page.once("dialog", (d) => d.accept());
    await click("#undo");
    await closed();
    await wait("#counter", "0");
    await click("#export");
    await get("#backup");
    await closed();
    const modified = JSON.parse(sample);
    modified.records[0].title += "edited";
    await open("other.json", JSON.stringify(modified), "#load-ref");
    await page.waitForSelector("#dialog-error:not([hidden])");
    await click("#close");
    await open("ref.json", sample, "#load-ref");
    await closed();
    assert.equal(await page.locator("#method-b").inputValue(), "2");
    await click("#export");
    await get("#backup");
    await closed();
    console.log(
      "OK",
      width,
      "검수, 점수 유지, 필터, 백업 복원, 파일 비교, CSV",
    );
    if (!offline) {
      await click("#open");
      await page.locator("#pick-file").setInputFiles(workbook);
      await page.waitForSelector("#mapping");
      assert.equal(await page.locator("[name=positive]").inputValue(), "B");
      await click("#analyze");
      await closed();
      await wait("#counter", "3");
      const danger =
        'id,title,content,label,pred_a,pred_b\n001,"<b>차량</b>",본문,1,?,0\n002,+1,분류,0,0,1\n003,이야기,글,,1,\n';
      await open("input.csv", danger);
      await click("#analyze");
      await closed();
      await wait("#counter", "3");
      assert.equal(
        await page.locator("#rows .article-name button b").count(),
        0,
      );
      assert.equal(
        await page.locator("[data-article]").first().innerText(),
        "<b>차량</b>",
      );
      assert.match(await val("#metrics"), /50\.0%/);
      await click("[data-pick=invalid_pos]");
      await wait("#counter", "1");
      await click("[data-pick=all]");
      await click("#export");
      await page.check("#include-text");
      assert.match(await get("#export-csv"), /'\+1/);
      const raw = await get("#backup");
      assert.equal(JSON.parse(raw).result.records[1].title, "+1");
      await closed();
      await open("missing.csv", "title,label\na,x");
      await click("#analyze");
      await page.waitForSelector("#dialog-error:not([hidden])");
      assert.match(await val("#dialog-error"), /2행/);
      await page.selectOption("[name=label]", "");
      await click("#analyze");
      await closed();
      await wait("#counter", "1");
      assert.match(await val("#matrix"), /정답 열/);
      await open("review.json", raw);
      await closed();
      await page.fill("#search", "이야기");
      await wait("#counter", "1");
      await open(
        "many.csv",
        "title,content,label,prediction\n" + "전기차,글,1,1\n".repeat(5000),
      );
      await click("#analyze");
      await closed();
      await wait("#counter", "5,000");
      await click("#pager button:last-child");
      assert.match(await val("#pager"), /11–20/);
      assert.equal(await page.locator("[data-article]").count(), 10);
      console.log(
        "OK",
        width,
        "엑셀, 잘못된 값, 기사 문자 표시, 빈 정답, 5천 행",
      );
    } else assert.equal(requests.length, 2);
    assert.equal(
      await page.evaluate(
        () => document.documentElement.scrollWidth > innerWidth + 1,
      ),
      false,
    );
    assert.deepEqual(issues, []);
  } finally {
    await context.close();
    await browser.close();
  }
}
