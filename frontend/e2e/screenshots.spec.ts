import { readFileSync } from "node:fs";
import path from "node:path";
import { type APIRequestContext, expect, test } from "@playwright/test";

// Regenerates the README screenshots in docs/screenshots. Skipped in normal runs:
//   SCREENSHOTS=1 npx playwright test screenshots
// It seeds the fresh e2e database with three eval cases, so the images show fictional data only.

test.skip(!process.env.SCREENSHOTS, "set SCREENSHOTS=1 to regenerate the README screenshots");
test.use({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2 });

const API = "http://localhost:8010";
const CASES = path.resolve(__dirname, "../../evals/cases");
const OUT = path.resolve(__dirname, "../../docs/screenshots");

async function seed(request: APIRequestContext, folder: string, opts: { assess?: boolean; review?: string } = {}) {
  const spec = JSON.parse(readFileSync(path.join(CASES, folder, "case.json"), "utf8"));
  const res = await request.post(`${API}/cases`, {
    data: {
      title: spec.title,
      client_name: spec.client_name,
      counterparty: spec.counterparty,
      description: spec.description,
      breach_date: spec.breach_date ?? null,
    },
  });
  const { id } = await res.json();
  for (const name of spec.documents as string[]) {
    await request.post(`${API}/cases/${id}/documents`, {
      multipart: {
        file: { name, mimeType: "text/plain", buffer: readFileSync(path.join(CASES, folder, name)) },
      },
    });
  }
  if (opts.assess) {
    const assessment = await (await request.post(`${API}/cases/${id}/assessments`)).json();
    if (opts.review) {
      await request.post(`${API}/cases/${id}/assessments/${assessment.id}/review`, {
        data: { decision: opts.review, note: "Checked against the hire agreement." },
      });
    }
  }
  return id as number;
}

async function shot(page: import("@playwright/test").Page, name: string) {
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: path.join(OUT, `${name}.png`) });
}

test("capture README screenshots", async ({ page, request }) => {
  await seed(request, "11-description-only");
  await seed(request, "07-near-limitation", { assess: true, review: "approved" });
  const worktops = await seed(request, "04-defective-worktops", { assess: true });

  await page.goto("/");
  await shot(page, "landing");

  await page.goto("/cases");
  await expect(page.getByRole("row").filter({ hasText: "Cracked quartz worktops" })).toBeVisible();
  await shot(page, "cases");

  await page.goto(`/cases/${worktops}`);
  await expect(page.getByRole("heading", { name: "Evidence readiness" })).toBeVisible();
  await shot(page, "case");

  await page.getByRole("button", { name: "View supply-agreement.txt" }).click();
  await expect(page.getByRole("dialog").locator("mark").first()).toBeVisible();
  await shot(page, "document-viewer");
  await page.keyboard.press("Escape");

  await page.goto("/legislation?q=the goods arrived cracked and we rejected them");
  await expect(page.getByText("Also searched for statutory terms")).toBeVisible();
  await shot(page, "legislation");
});
