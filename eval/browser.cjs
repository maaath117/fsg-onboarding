const { chromium } = require("playwright");
const path = require("path"),
  fs = require("fs"),
  assert = require("assert"),
  { pathToFileURL } = require("url");
const folder = "logs/browser/";
fs.mkdirSync(folder, { recursive: true });
(async () => {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  try {
    for (const [width, height] of [
      [1440, 960],
      [390, 844],
      [1024, 768],
      [1280, 800],
      [320, 700],
    ]) {
      const p = await browser.newPage({
        viewport: { width, height },
        acceptDownloads: true,
      });
      const errors = [];
      p.on("pageerror", (e) => errors.push(e.message));
      p.on("console", (m) => {
        if (m.type() === "error") errors.push(m.text());
      });
      p.setDefaultTimeout(3000);
      await p.goto(pathToFileURL(path.resolve("一次告知工作台.html")).href);
      const check = async () => {
        assert.deepEqual(errors, []);
        const w = await p.evaluate(() => document.documentElement.scrollWidth);
        assert(w <= width, "overflow " + width + " " + w);
      };
      await check();
      console.log(width, await p.title(), await p.locator(".item").count());
      if ([1440, 390].includes(width))
        await p.screenshot({
          path: folder + (width === 1440 ? "desktop" : "mobile") + ".png",
          fullPage: true,
        });
      assert.equal(await p.locator(".timeline li").count(), 5);
      assert((await p.innerText(".timeline")).includes("成员 D · 何炎锋"));
      await p.click('nav [data-tab="1"]');
      await check();
      assert.equal(await p.locator(".diff").count(), 5);
      await p.selectOption("#to", "SH-2025.2");
      assert.equal(await p.locator(".diff").count(), 0);
      await p.click('nav [data-tab="0"]');
      for (const i of [2, 3]) {
        await p.click('.item[data-item="' + i + '"]');
        await p.selectOption("#quantity", "1");
        await p.click("#save");
        assert.equal(await p.locator(".paper").count(), i === 2 ? 0 : 1);
      }
      await p.waitForTimeout(width === 1440 ? 2800 : 500);
      await check();
      assert((await p.innerText(".paper")).includes("3 张"));
      if (width === 1440) {
        await p.evaluate(() => window.scrollTo(0, 0));
        await p.screenshot({ path: folder + "ready.png", fullPage: true });
      }
      const download = async (which, file) => {
        const [dl] = await Promise.all([
          p.waitForEvent("download"),
          p.click('[data-action="' + which + '"]'),
        ]);
        await dl.saveAs(folder + file);
      };
      await download("draft", "draft.txt");
      await p.click('nav [data-tab="2"]');
      assert((await p.innerText("#content")).includes("Agent 5 · 独立复核"));
      assert((await p.innerText("#content")).includes("独立复核通过"));
      await download("receipt", "receipt.json");
      await check();
      await p.click('[data-action="reset"]');
      assert.equal(await p.locator(".paper").count(), 0);
      for (let i = 0; i < 9; i++) {
        if (width > 1040) await p.click('[data-case="' + i + '"]');
        else await p.selectOption("#casePick", String(i));
        await check();
        if ([1, 4, 7].includes(i))
          assert((await p.innerText(".summary")).includes("选交未交 1"));
        if (i === 7 && width === 390) {
          await p.evaluate(() => window.scrollTo(0, 0));
          await p.screenshot({ path: folder + "optional.png", fullPage: true });
        }
        if (i === 1) assert(!(await p.innerText(".paper")).includes("储蓄卡"));
        if ([2, 3, 5, 8].includes(i))
          assert.equal(await p.locator(".paper").count(), 0);
      }
      await p.close();
    }
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
