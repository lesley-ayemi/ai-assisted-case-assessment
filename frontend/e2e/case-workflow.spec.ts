import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";

// Eval case 04: a buyer rejecting cracked worktops. Documents are uploaded from the eval set.
const CASE_DIR = path.resolve(__dirname, "../../evals/cases/04-defective-worktops");
const spec = JSON.parse(readFileSync(path.join(CASE_DIR, "case.json"), "utf8"));

test("solicitor takes a case from intake to approved PDF report", async ({ page }) => {
  // Intake
  // The landing page links to the app. Checked by href and then visited directly: on a cold
  // dev server a click that lands during hydration is sometimes lost, which made this flaky.
  await page.goto("/");
  await expect(page.getByRole("link", { name: "Open the demo" }).first()).toHaveAttribute("href", "/cases");
  await page.goto("/cases");
  await page.getByRole("main").getByRole("link", { name: "New case" }).first().click();
  await page.getByLabel("Title").fill(spec.title);
  await page.getByLabel("Client").fill(spec.client_name);
  await page.getByLabel("Counterparty").fill(spec.counterparty);
  await page.getByLabel("Date of alleged breach").fill(spec.breach_date);
  await page.getByLabel("What happened?").fill(spec.description);
  await page.getByRole("button", { name: "Create case" }).click();

  await expect(page).toHaveURL(/\/cases\/\d+$/);
  await expect(page.getByRole("heading", { name: spec.title })).toBeVisible();
  await expect(page.getByText("None uploaded yet.")).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Breadcrumb" })).toContainText(spec.title);
  await expect(page.getByText("Stub mode: no AI model")).toBeVisible(); // the e2e backend runs the stub
  await expect(page.getByRole("heading", { name: "Limitation period" })).toBeVisible();
  await expect(page.getByText(/left to issue a claim|ago$/)).toBeVisible();

  // Upload the documents one at a time, waiting for each to be listed
  const fileInput = page.locator('input[type="file"]');
  for (const name of spec.documents as string[]) {
    await fileInput.setInputFiles(path.join(CASE_DIR, name));
    await expect(page.getByRole("list", { name: "Documents" }).getByText(name)).toBeVisible();
  }

  // Assessment. The stub answers instantly, so hold the request briefly to see the progress panel.
  await page.route("**/cases/*/assessments", async (route) => {
    if (route.request().method() === "POST") await new Promise((r) => setTimeout(r, 1500));
    await route.continue();
  });
  await page.getByRole("button", { name: "Run assessment" }).click();
  await expect(page.getByText("Running the assessment")).toBeVisible();
  await expect(page.getByRole("button", { name: "Running…" })).toBeDisabled();
  await expect(page.getByRole("heading", { name: "Evidence readiness" })).toBeVisible();
  await expect(page.getByText(/^\d{1,3}\/100$/)).toBeVisible();

  // Triage band: a label with reasons, and no percentage
  const triage = page.locator("section", { has: page.getByRole("heading", { name: "Merit triage" }) }).last();
  await expect(triage.getByText(/^(Weak|Unclear|Promising)$/)).toBeVisible();
  const band = (await triage.getByText(/^(Weak|Unclear|Promising)$/).textContent())!;
  await expect(triage.getByRole("list", { name: "Reasons for the triage band" }).getByRole("listitem")).toHaveCount(6);
  // The supplier blames the client's handling: listed against, not counted as evidence
  await expect(triage).toContainText("Causation: no verified evidence");
  await expect(triage).toContainText("Causation: 1 verified quote helps the other side");
  await expect(triage).not.toContainText("%");

  // The points per element add up to the score shown
  const score = Number((await page.getByText(/^\d{1,3}\/100$/).textContent())!.split("/")[0]);
  const rows = page.getByRole("table").getByRole("row");
  await expect(rows).toHaveCount(7); // header and six elements
  const earned = await rows.evaluateAll((trs) =>
    trs.slice(1).map((tr) => Number(tr.querySelectorAll("td")[2].textContent!.split("/")[0])),
  );
  expect(Math.abs(earned.reduce((a, b) => a + b, 0) - score)).toBeLessThanOrEqual(0.5); // score is rounded
  await expect(page.getByText("Draft: not yet reviewed")).toBeVisible();

  const facts = page.getByRole("list", { name: "Extracted facts" }).getByRole("listitem");
  await expect(facts.first()).toBeVisible();
  expect(await facts.count()).toBe(4); // the rest are behind "Show more"
  await page.getByRole("button", { name: /^Show \d+ more facts?/ }).click();
  expect(await facts.count()).toBeGreaterThanOrEqual(6);
  const blame = facts.filter({ has: page.locator("blockquote", { hasText: "caused by your handling on site" }) });
  await expect(blame).toContainText("Helps the other side");
  await page.getByRole("button", { name: "Show fewer" }).click();
  expect(await facts.count()).toBe(4);
  await expect(page.getByText("quote not found in source")).toHaveCount(0);

  // The client's account highlights the passages facts quote from it
  const account = page.locator("section", { has: page.getByRole("heading", { name: "Client's account" }) });
  await expect(account.locator("mark").first()).toBeVisible();

  // Each document can be opened, with the passages facts quote highlighted
  const firstDoc = (spec.documents as string[])[0];
  await page.getByRole("button", { name: `View ${firstDoc}` }).click();
  const viewer = page.getByRole("dialog", { name: firstDoc });
  await expect(viewer).toBeVisible();
  await expect(viewer.locator("mark").first()).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(viewer).toBeHidden();

  // Retrieved legislation is cited and verified against the statute text
  await expect(page.getByRole("link", { name: "Sale of Goods Act 1979, s.14" }).first()).toBeVisible();
  await expect(page.getByText("verified against statute text").first()).toBeVisible();

  // Limitation Act s.5 is applied by rule, not retrieved
  await page.getByText(/Provisions considered/).click();
  await expect(page.getByText("applied by the date rules")).toBeVisible();

  // PDF report downloads with a descriptive filename
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("link", { name: "Download PDF report" }).click(),
  ]);
  expect(download.suggestedFilename()).toMatch(/^assessment-\d+-cracked-quartz-worktops\.pdf$/);
  const pdf = readFileSync(await download.path());
  expect(pdf.subarray(0, 5).toString()).toBe("%PDF-");

  // Solicitor review closes the loop
  await page.getByRole("button", { name: "Record decision" }).click();
  await expect(page.getByText("Choose a decision first.")).toBeVisible();
  await page.locator("label").filter({ hasText: "Broadly right" }).click(); // the option card
  await expect(page.getByRole("radio", { name: /Approve with amendments/ })).toBeChecked();
  await page.getByRole("button", { name: "Approve with amendments" }).click();
  await expect(page.getByText("Add a note saying what needs correcting.")).toBeVisible();
  await page.getByLabel("Review note").fill("Causation needs client instructions.");
  await page.getByRole("button", { name: "Approve with amendments" }).click();
  await expect(page.getByText("“Causation needs client instructions.”")).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve with amendments" })).toHaveCount(0);

  // The case list reflects the review
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Cases" }).click();
  const row = page.getByRole("row").filter({ hasText: spec.title });
  await expect(row).toContainText("Reviewed");
  await expect(row).toContainText(band);

  // The stage strip filters the list
  const stages = page.getByRole("navigation", { name: "Filter cases by stage" });
  await stages.getByRole("link", { name: /^Reviewed/ }).click();
  await expect(page).toHaveURL(/status=reviewed/);
  await expect(page.getByRole("row").filter({ hasText: spec.title })).toBeVisible();
  await stages.getByRole("link", { name: /^Intake/ }).click();
  await expect(page.getByRole("row").filter({ hasText: spec.title })).toHaveCount(0);
});

test("unsupported uploads are rejected with a clear message", async ({ page, request }) => {
  const res = await request.post("http://localhost:8010/cases", {
    data: {
      title: "Upload check", client_name: "A Ltd", counterparty: "B Ltd",
      description: "Test case for upload validation.", breach_date: null,
    },
  });
  const { id } = await res.json();

  await page.goto(`/cases/${id}`);
  await expect(page.getByText("Breach date unknown")).toBeVisible();
  await page.locator('input[type="file"]').setInputFiles({
    name: "photo.png", mimeType: "image/png", buffer: Buffer.from([0x89, 0x50, 0x4e, 0x47]),
  });
  await expect(page.getByRole("alert").filter({ hasText: /\S/ })).toBeVisible();
  await expect(page.getByText("None uploaded yet.")).toBeVisible();
});

test("legislation search finds the Late Payment Act for an unpaid invoice", async ({ page }) => {
  await page.goto("/legislation");
  await page.getByRole("button", { name: "customer has not paid our invoice" }).click();
  await expect(
    page.getByText(/Late Payment of Commercial Debts \(Interest\) Act 1998/).first(),
  ).toBeVisible();

  // The plain-English query is shown widened with statutory terms
  const expansion = page.getByText("Also searched for statutory terms").locator("..");
  await expect(expansion).toContainText("qualifying debt");

  // Results can be narrowed to one Act
  const filter = page.getByRole("button", { name: /^Late Payment of Commercial Debts/ });
  await filter.click();
  await expect(filter).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByText("Best match")).toBeVisible();
  await page.getByRole("button", { name: "Show all Acts" }).click();
  await expect(filter).toHaveAttribute("aria-pressed", "false");
});

test("breach date accepts UK dates, rejects impossible ones and flags limitation", async ({ page }) => {
  await page.goto("/cases/new");
  const date = page.getByLabel("Date of alleged breach");

  await date.fill("31/02/2025");
  await expect(page.getByText("Enter a date like 12/09/2025")).toBeVisible();
  await page.getByLabel("Title").fill("Date check");
  await page.getByLabel("Client", { exact: true }).fill("A Ltd");
  await page.getByLabel("Counterparty").fill("B Ltd");
  await page.getByLabel("What happened?").fill("Testing the date field.");
  await page.getByRole("button", { name: "Create case" }).click();
  await expect(page).toHaveURL(/\/cases\/new$/); // invalid date blocks submission

  await date.fill("1/3/2019");
  await date.blur();
  await expect(date).toHaveValue("01/03/2019");
  await expect(page.getByText("Limitation period ended on 1 March 2025")).toBeVisible();

  await page.getByRole("button", { name: "Choose date from calendar" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("button", { name: "Clear" }).click();
  await expect(date).toHaveValue("");
});

test("several documents upload at once, and a bad one doesn't stop the rest", async ({ page, request }) => {
  const res = await request.post("http://localhost:8010/cases", {
    data: {
      title: "Batch upload", client_name: "A Ltd", counterparty: "B Ltd",
      description: "Test case for batch upload.", breach_date: null,
    },
  });
  const { id } = await res.json();

  await page.goto(`/cases/${id}`);
  await page.getByLabel("Upload documents").setInputFiles([
    ...(spec.documents as string[]).map((name) => ({
      name, mimeType: "text/plain", buffer: readFileSync(path.join(CASE_DIR, name)),
    })),
    { name: "photo.png", mimeType: "image/png", buffer: Buffer.from([0x89, 0x50, 0x4e, 0x47]) },
  ]);

  const docs = page.getByRole("list", { name: "Documents" });
  for (const name of spec.documents as string[]) await expect(docs.getByText(name)).toBeVisible();
  await expect(page.getByRole("alert").filter({ hasText: "isn't supported" })).toBeVisible();
  await page.getByRole("button", { name: "Dismiss photo.png" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "isn't supported" })).toHaveCount(0);
});

test("questions for the solicitor can be ticked off and stay ticked", async ({ page, request }) => {
  const res = await request.post("http://localhost:8010/cases", {
    data: {
      title: "Questions check", client_name: "A Ltd", counterparty: "B Ltd",
      description: "They did not pay for the work we did.", breach_date: null,
    },
  });
  const { id } = await res.json();
  await request.post(`http://localhost:8010/cases/${id}/assessments`);

  await page.goto(`/cases/${id}`);
  const list = page.getByRole("list", { name: "Questions for the solicitor" });
  const total = await list.getByRole("listitem").count();
  expect(total).toBeGreaterThan(1);
  await expect(page.getByText(`${total} open`)).toBeVisible();

  await list.getByRole("listitem").first().click();
  await expect(list.getByRole("checkbox").first()).toBeChecked();
  await expect(page.getByText(`${total - 1} open`)).toBeVisible();

  await page.reload();
  await expect(page.getByRole("list", { name: "Questions for the solicitor" }).getByRole("checkbox").first()).toBeChecked();
});

test("the sample case fills the form and creates a case", async ({ page }) => {
  await page.goto("/cases/new");
  await page.getByRole("button", { name: "Use sample case" }).click();
  await expect(page.getByLabel("Title")).toHaveValue(spec.title);
  await expect(page.getByLabel("Date of alleged breach")).toHaveValue("12/09/2025");
  await expect(page.getByText("Limitation period ends on 12 September 2031")).toBeVisible();
  await page.getByRole("button", { name: "Create case" }).click();
  await expect(page).toHaveURL(/\/cases\/\d+$/);
  await expect(page.getByRole("heading", { name: spec.title })).toBeVisible();
});

test("unknown pages and missing cases show a helpful not-found page", async ({ page }) => {
  const res = await page.goto("/no-such-page");
  expect(res?.status()).toBe(404);
  await expect(page.getByRole("heading", { name: "This page isn't in the file" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Go to cases" })).toHaveAttribute("href", "/cases");

  await page.goto("/cases/99999");
  await expect(page.getByRole("heading", { name: "This case doesn't exist" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible(); // still inside the app
});

test("a slow API shows a waking-up notice that goes once it answers", async ({ page }) => {
  // Hold the case list for longer than the five-second threshold, like a cold start on Render.
  await page.route(/\/cases$/, async (route) => {
    if (route.request().method() !== "GET" || route.request().resourceType() === "document") {
      return route.continue();
    }
    await new Promise((resolve) => setTimeout(resolve, 6500));
    await route.continue();
  });
  await page.goto("/cases");
  const notice = page.getByRole("status").filter({ hasText: "Waking up the demo" });
  await expect(notice).toBeVisible({ timeout: 8000 });
  await expect(notice).toBeHidden({ timeout: 8000 });
});

test("a client sends a dispute through the public form and the firm receives it", async ({ page }) => {
  await page.goto("/intake");
  await expect(page.getByRole("heading", { name: "Tell us about your dispute" })).toBeVisible();
  await expect(page.getByRole("link", { name: /cases/i })).toHaveCount(0); // no way into the firm's side

  // Step 1 won't continue until the required answers are given
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("heading", { name: "What happened" })).toBeVisible();
  await page.getByRole("radio", { name: "Goods were faulty or never arrived" }).check();
  await page.getByLabel("Who is the dispute with?").fill("Intake Test Supplies Ltd");
  await page.getByLabel("What was agreed?").fill("We ordered 40 desks under a signed agreement.");
  await page.getByLabel("What went wrong?").fill("Twelve desks arrived cracked.");
  await page.getByLabel(/When did it go wrong/).fill("12/09/2019");
  await expect(page.getByText(/Limitation period/)).toHaveCount(0); // that's for a solicitor to say
  await page.getByRole("button", { name: "Continue" }).click();

  // Step 2: a file it can't take is refused with a reason, the rest are kept
  await page.getByLabel("Add documents").setInputFiles([
    { name: "order.txt", mimeType: "text/plain", buffer: Buffer.from("PURCHASE ORDER for 40 desks") },
    { name: "photo.png", mimeType: "image/png", buffer: Buffer.from("x") },
  ]);
  await expect(page.getByText("photo.png isn't a PDF, text or email file.")).toBeVisible();
  await expect(page.getByRole("list", { name: "Files to send" }).getByRole("listitem")).toHaveCount(1);

  // Going back keeps the answers
  await page.getByRole("button", { name: "Back" }).click();
  await expect(page.getByLabel("What went wrong?")).toHaveValue("Twelve desks arrived cracked.");
  await expect(page.getByLabel(/When did it go wrong/)).toHaveValue("12/09/2019");
  await expect(page.getByRole("radio", { name: "Goods were faulty or never arrived" })).toBeChecked();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Continue" }).click();

  await page.getByLabel("Who has the claim?").fill("Northgate Studios");
  await page.getByLabel("Your name").fill("Sam Okoro");
  await page.getByLabel("Email").fill("sam@northgate.example");
  await page.getByRole("button", { name: "Send to the firm" }).click(); // box not ticked: stays put
  await expect(page.getByRole("heading", { name: "About you", exact: true })).toBeVisible();
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Send to the firm" }).click();

  await expect(page.getByRole("heading", { name: "We have your details" })).toBeVisible();
  const reference = (await page.getByText(/^CQ-[A-Z0-9]{8}$/).textContent())!;

  // The firm sees it at the Intake stage, marked as sent by the client
  await page.goto("/cases?status=intake");
  const row = page.getByRole("row").filter({ hasText: "Intake Test Supplies Ltd" });
  await expect(row).toContainText("Sent by the client");
  await row.getByRole("link").click();
  await expect(page.getByText(reference)).toBeVisible();
  await expect(page.getByRole("link", { name: "sam@northgate.example" })).toBeVisible();
  await expect(page.getByRole("button", { name: "View order.txt" })).toBeVisible();
});

test("a solicitor adds a judgment, and only an exact quote is accepted", async ({ page, request }) => {
  const api = "http://localhost:8010";
  const created = await request.post(`${api}/cases`, {
    data: { title: "Case law test", client_name: "A Ltd", counterparty: "B Ltd", description: "They sent cracked goods." },
  });
  const { id } = await created.json();
  await request.post(`${api}/cases/${id}/assessments`);
  await page.goto(`/cases/${id}`);
  const panel = page.locator("section", { has: page.getByRole("heading", { name: "Case law" }) }).last();

  // Suggested searches open Find Case Law itself
  await expect(panel.getByRole("link", { name: /Sale of Goods Act 1979, s\./ }).first()).toHaveAttribute(
    "href",
    /^https:\/\/caselaw\.nationalarchives\.gov\.uk\/search\?query=%22Sale\+of\+Goods\+Act\+1979%22/,
  );

  await panel.getByRole("button", { name: "Add a judgment" }).click();
  await panel.getByLabel("Judgment").fill("[2099] EWHC 1 (Comm)");
  await panel.getByLabel("Quote").fill("The worktops were of satisfactory quality, and the claim fails.");
  await panel.getByRole("button", { name: "Check and add" }).click();
  await expect(panel.getByRole("alert")).toContainText("Those words aren't in Example Kitchens Ltd v Example Stone Ltd");

  // The form keeps what was typed, so the quote can be corrected
  await expect(panel.getByLabel("Judgment")).toHaveValue("[2099] EWHC 1 (Comm)");
  await panel.getByLabel("Quote").fill("The worktops were not of satisfactory quality");
  await panel.getByLabel(/Why it matters/).fill("Same defect as here.");
  await panel.getByRole("button", { name: "Check and add" }).click();
  const added = panel.getByRole("list", { name: "Judgments" }).getByRole("listitem");
  await expect(added).toContainText("found word for word in paragraph 2");
  await expect(added).toContainText("[2099] EWHC 1 (Comm), The Commercial Court, 1 February 2099");
  await expect(panel).toContainText("Open Justice - Licence v2.0");

  await panel.getByRole("button", { name: /^Check .* again$/ }).click();
  await expect(added).toContainText("found word for word");
  await panel.getByRole("button", { name: /^Remove / }).click();
  await expect(added).toHaveCount(0);
});

// Eval case 21: dismissed by text. Dates are before 1 October 2026, and Acas adds 28 days.
const DISMISSAL_DIR = path.resolve(__dirname, "../../evals/cases/21-dismissed-without-process");
const dismissal = JSON.parse(readFileSync(path.join(DISMISSAL_DIR, "case.json"), "utf8"));

test("an unfair dismissal claim gets its own dates, elements and statutes", async ({ page }) => {
  await page.goto("/cases/new");
  await page.getByRole("radio", { name: /Unfair dismissal/ }).check();
  await expect(page.getByLabel("Date of alleged breach")).toHaveCount(0);
  await page.getByRole("button", { name: "Use sample case" }).click();
  await expect(page.getByLabel("Employer")).toHaveValue(dismissal.counterparty);
  await expect(page.getByLabel("Employment started")).toHaveValue("01/03/2021");

  // Dates that can't be right are explained in plain words
  await page.getByLabel("Acas certificate received").fill("01/10/2026");
  await page.getByRole("button", { name: "Create case" }).click();
  await expect(page.getByText("The Acas certificate can't be earlier than the date Acas was contacted")).toBeVisible();
  await page.getByLabel("Acas certificate received").fill("17/11/2026");
  await page.getByRole("button", { name: "Create case" }).click();

  await expect(page).toHaveURL(/\/cases\/\d+$/);
  await expect(page.getByRole("heading", { name: "Tribunal time limit" })).toBeVisible();
  await expect(page.getByText("14 January 2027, with time added by Acas early conciliation")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Limitation period" })).toHaveCount(0);

  await page
    .locator('input[type="file"]')
    .setInputFiles((dismissal.documents as string[]).map((name) => path.join(DISMISSAL_DIR, name)));
  await expect(page.getByRole("list", { name: "Documents" }).getByRole("listitem")).toHaveCount(4);
  await page.getByRole("button", { name: "Run assessment" }).click();
  const triage = page.locator("section", { has: page.getByRole("heading", { name: "Merit triage" }) }).last();
  await expect(triage).toContainText("of 5 claim elements");
  await expect(triage).toContainText("Unfairness:");
  await expect(triage).not.toContainText("Causation");
  await expect(page.getByText("Employment Rights Act 1996, s.111").first()).toBeVisible();
});

test("a client can report a dismissal on the public form", async ({ page }) => {
  await page.goto("/intake");
  await page.getByRole("radio", { name: "I lost my job or was forced to resign" }).check();
  await page.getByLabel("Who did you work for?").fill("Harrow Lane Logistics Ltd");
  await page.getByLabel("What was your job?").fill("I was a warehouse supervisor, an employee.");
  await page.getByLabel("How did it end?").fill("My manager dismissed me by text with no meeting.");
  await page.getByLabel("When did you start?").fill("01/03/2021");
  await page.getByLabel("When was your last day?").fill("18/09/2026");
  await page.getByRole("button", { name: /Next|Continue/ }).click();
  await expect(page.getByText("the dismissal letter, and any warnings or texts, including ones")).toBeVisible();
  await page.getByRole("button", { name: /Next|Continue/ }).click();
  await page.getByLabel("Who has the claim?").fill("Maya Trent");
  await page.getByLabel("Your name").fill("Maya Trent");
  await page.getByLabel("Email").fill("maya@example.com");
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByRole("heading", { name: "We have your details" })).toBeVisible();
  await expect(page.getByText(/you have to contact Acas before you can claim/)).toBeVisible();

  await page.goto("/cases");
  await page.getByRole("link", { name: "Dismissal: Harrow Lane Logistics Ltd" }).first().click();
  await expect(page.getByRole("heading", { name: "Tribunal time limit" })).toBeVisible();
});

test("the value panel works out the track, fees and what is at stake", async ({ page, request }) => {
  const created = await request.post("http://localhost:8010/cases", {
    data: { title: "Value check", client_name: "A Ltd", counterparty: "B Ltd", description: "Cracked worktops." },
  });
  await page.goto(`/cases/${(await created.json()).id}`);
  const panel = page.locator("section", { has: page.getByRole("heading", { name: "Value and cost" }) }).last();
  await panel.getByRole("button", { name: "Add figures" }).click();

  // An amount that isn't a number is explained, and nothing is saved
  await panel.getByLabel("Amount claimed").fill("about 18k");
  await panel.getByRole("radio", { name: /Damages/ }).check();
  await panel.getByRole("button", { name: "Save figures" }).click();
  await expect(panel.getByRole("alert")).toContainText("Enter amounts in pounds");

  await panel.getByLabel("Amount claimed").fill("£18,500");
  await panel.getByRole("button", { name: "Save figures" }).click();
  await expect(panel.getByText("Fast track")).toBeVisible();
  await expect(panel).toContainText("£925");
  await expect(panel).toContainText("£12,983");
  await expect(panel).toContainText("Add the firm's expected costs");

  await panel.getByRole("button", { name: "Edit figures" }).click();
  await expect(panel.getByRole("radio", { name: /Damages/ })).toBeChecked();
  await panel.getByLabel("Own legal costs to trial").fill("15,000");
  await panel.getByRole("button", { name: "Save figures" }).click();
  await expect(panel).toContainText("£16,483 left for the client");
  await expect(panel).toContainText("£29,527 out of pocket");
  await page.reload();
  await expect(panel).toContainText("£29,527 out of pocket");
});

test("a dismissal shows the basic and compensatory awards", async ({ page, request }) => {
  const created = await request.post("http://localhost:8010/cases", {
    data: {
      title: "Award check",
      client_name: "A",
      counterparty: "B Ltd",
      description: "I was dismissed.",
      claim_type: "unfair_dismissal",
      employment_started: "2018-02-05",
      breach_date: "2026-11-06",
    },
  });
  await page.goto(`/cases/${(await created.json()).id}`);
  const panel = page.locator("section", { has: page.getByRole("heading", { name: "Value and cost" }) }).last();
  await panel.getByRole("button", { name: "Add figures" }).click();
  await expect(panel.getByRole("radio")).toHaveCount(0);
  await panel.getByLabel("Weekly pay").fill("615.38");
  await panel.getByLabel("Age when employment ended").fill("44");
  await panel.getByLabel("Pay and benefits lost").fill("9500");
  await panel.getByRole("button", { name: "Save figures" }).click();
  await expect(panel).toContainText("£5,846.11");
  await expect(panel).toContainText("9.5 weeks at £615.38, for 8 full years of service");
  await expect(panel).toContainText("There is no fee to make a claim");
});
