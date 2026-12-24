/**
 * Pictures of the start screen (src/assets/models): each template with its first sizes, as the 3D view draws it, on a clear ground.
 * Start the program (http://localhost:8000) with a fresh build, then: node scripts/pictures.mjs   (needs Playwright)
 */
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { writeFileSync } from "node:fs";
const { chromium } = createRequire(import.meta.url)("playwright");
const out = fileURLToPath(new URL("../src/assets/models/", import.meta.url));
const only = process.argv.slice(2);
const TYPES = ["house", "building", "warehouse", "truss2d", "space_truss", "lattice_roof", "blank"];

const browser = await chromium.launch({ args: ["--use-gl=swiftshader", "--enable-unsafe-swiftshader"] });
await Promise.all(["dark", "light"].map(async (theme) => {
  const page = await browser.newPage({ viewport: { width: 1700, height: 860 } });
  await page.addInitScript((t) => { localStorage.setItem("theme", t); localStorage.setItem("lang", "en"); localStorage.setItem("panel.left", "0"); localStorage.setItem("panel.right", "0"); }, theme);
  await page.goto("http://localhost:8000");
  await page.waitForSelector("main canvas", { timeout: 60000 });
  for (const type of TYPES.filter((t) => !only.length || only.includes(t))) {
    if (!(await page.$(`[data-structure=${type}]`))) await page.click("header button[aria-label=Home]");
    await page.click(`[data-structure=${type}]`);
    await page.waitForSelector(".notice", { timeout: 60000 });
    if (await page.$('[role=toolbar] >> text=Done')) await page.keyboard.press("Escape");
    await page.click("button[aria-label='What is shown']");
    const dims = page.locator("button[role=switch]", { hasText: "Dimensions" });
    if ((await dims.getAttribute("aria-checked")) === "true") await dims.click();
    await page.keyboard.press("Escape");
    await page.waitForTimeout(1500);
    const url = await page.evaluate(() => {
      const src = document.querySelector("main canvas"), W = src.width, H = src.height;
      const c = document.createElement("canvas"); c.width = W; c.height = H;
      const g = c.getContext("2d"); g.drawImage(src, 0, 0);
      g.clearRect(0, H - 140, 140, 140);                    // the axes
      const d = g.getImageData(0, 0, W, H).data;
      let x0 = W, y0 = H, x1 = 0, y1 = 0;
      for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) if (d[(y * W + x) * 4 + 3] > 60) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
      const k = Math.min(520 / (x1 - x0), 264 / (y1 - y0)), t = document.createElement("canvas");
      t.width = Math.round((x1 - x0) * k); t.height = Math.round((y1 - y0) * k);
      const q = t.getContext("2d"); q.imageSmoothingQuality = "high"; q.drawImage(c, x0, y0, x1 - x0, y1 - y0, 0, 0, t.width, t.height);
      return t.toDataURL("image/webp", 0.82);
    });
    writeFileSync(`${out}${type}-${theme}.webp`, Buffer.from(url.split(",")[1], "base64"));
  }
  await page.close();
}));
await browser.close();
