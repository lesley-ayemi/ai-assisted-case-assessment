"use client";

import { FileText } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import DateField from "@/components/DateField";
import FormField from "@/components/FormField";
import { btn, field, Spinner } from "@/components/ui";
import { api, CLAIM_LABELS, type CaseCreate, type ClaimType } from "@/lib/api";

// Eval case 04 (evals/cases/04-defective-worktops), so a demo can get to an assessment quickly.
const NO_EMPLOYMENT_DATES = { employment_started: null, acas_from: null, acas_to: null };

const CONTRACT_SAMPLE: CaseCreate = {
  ...NO_EMPLOYMENT_DATES,
  claim_type: "contract",
  title: "Cracked quartz worktops",
  client_name: "Linden Kitchens Ltd",
  counterparty: "Stoneway Surfaces Ltd",
  breach_date: "2025-09-12",
  description:
    "We ordered 2,000 quartz worktops from Stoneway for a housing development. When they arrived on 12 September 2025 our inspection found about 600 were cracked. We rejected the cracked ones the same week. Stoneway will not replace them, so we have a quote of £18,500 from another supplier to make up the shortfall.",
};

// Eval case 21 (evals/cases/21-dismissed-without-process).
const DISMISSAL_SAMPLE: CaseCreate = {
  claim_type: "unfair_dismissal",
  title: "Warehouse supervisor dismissed by text",
  client_name: "Maya Trent",
  counterparty: "Harrow Lane Logistics Ltd",
  breach_date: "2026-09-18",
  employment_started: "2021-03-01",
  acas_from: "2026-10-20",
  acas_to: "2026-11-17",
  description:
    "I was a warehouse supervisor at Harrow Lane Logistics for five and a half years. On 18 September 2026 my manager sent me a text saying I was dismissed for taking stock home. I never took anything. There was no meeting and nobody asked me what happened. I appealed and they ignored it. I have been out of work since and have lost about £2,350 a month.",
};

const EMPTY: CaseCreate = {
  ...NO_EMPLOYMENT_DATES,
  claim_type: "contract",
  title: "",
  client_name: "",
  counterparty: "",
  breach_date: null,
  description: "",
};

const CLAIM_NOTES: Record<ClaimType, string> = {
  contract: "Unpaid money, faulty goods, poor work or a contract ended early.",
  unfair_dismissal: "An employee who was dismissed or forced to resign.",
};

const PROMPTS: Record<ClaimType, string[]> = {
  contract: [
    "What was agreed, and when",
    "What went wrong, and when it happened",
    "What the client has done about it so far",
    "What it has cost, or will cost",
  ],
  unfair_dismissal: [
    "The job, and how long they did it",
    "How it ended, and the reason given",
    "Any warning, meeting or appeal",
    "Pay lost, and any new work",
  ],
};

function Section({ title, note, children }: { title: string; note: string; children: React.ReactNode }) {
  return (
    <fieldset className="grid gap-x-8 gap-y-4 border-t border-line-soft px-6 py-6 first-of-type:border-t-0 md:grid-cols-[180px_minmax(0,1fr)]">
      <div>
        <legend className="text-sm font-medium">{title}</legend>
        <p className="mt-1 text-xs leading-relaxed text-ink-soft">{note}</p>
      </div>
      <div className="space-y-5">{children}</div>
    </fieldset>
  );
}

export default function NewCase() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [values, setValues] = useState<CaseCreate>(EMPTY);
  const [formKey, setFormKey] = useState(0); // remounts the inputs when the sample is loaded
  const [words, setWords] = useState(0);
  const [claim, setClaim] = useState<ClaimType>("contract");
  const dismissal = claim === "unfair_dismissal";

  const countWords = (text: string) => text.trim().split(/\s+/).filter(Boolean).length;

  function loadSample() {
    const sample = dismissal ? DISMISSAL_SAMPLE : CONTRACT_SAMPLE;
    setValues(sample);
    setWords(countWords(sample.description));
    setFormKey((k) => k + 1);
  }

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const day = (name: string) => (f.get(name) as string) || null;
    setSaving(true);
    setError(null);
    try {
      const created = await api.createCase({
        title: String(f.get("title")).trim(),
        client_name: String(f.get("client_name")).trim(),
        counterparty: String(f.get("counterparty")).trim(),
        description: String(f.get("description")).trim(),
        claim_type: claim,
        breach_date: day("breach_date"),
        employment_started: day("employment_started"),
        acas_from: day("acas_from"),
        acas_to: day("acas_to"),
      });
      router.push(`/cases/${created.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create the case");
      setSaving(false);
    }
  }

  return (
    <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_280px]">
      <form key={formKey} onSubmit={onSubmit} className="rounded-lg border bg-white">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line-soft px-6 py-4">
          <div>
            <h1 className="text-xl font-semibold tracking-tight">New case</h1>
            <p className="mt-0.5 text-sm text-ink-soft">You can upload documents on the next screen.</p>
          </div>
          <button type="button" onClick={loadSample} className={btn.secondary}>
            <FileText size={15} aria-hidden />
            Use sample case
          </button>
        </div>

        <Section title="The matter" note="The type of claim sets what has to be proved and the time limit.">
          <div role="radiogroup" aria-label="Type of claim" className="grid gap-3 sm:grid-cols-2">
            {(Object.keys(CLAIM_LABELS) as ClaimType[]).map((type) => (
              <label
                key={type}
                className="flex cursor-pointer items-start gap-2.5 rounded-md border px-3 py-2.5 text-sm has-checked:border-brand has-checked:bg-brand-tint"
              >
                <input
                  type="radio"
                  name="claim_type"
                  value={type}
                  checked={claim === type}
                  onChange={() => setClaim(type)}
                  className="mt-0.5 accent-brand"
                />
                <span>
                  <span className="font-medium">{CLAIM_LABELS[type]}</span>
                  <span className="mt-0.5 block text-xs text-ink-soft">{CLAIM_NOTES[type]}</span>
                </span>
              </label>
            ))}
          </div>
          <FormField label="Title">
            <input name="title" required defaultValue={values.title} className={field} placeholder="Cracked quartz worktops" />
          </FormField>
        </Section>

        <Section title="Parties" note="Who you act for, and who the claim is against.">
          <div className="grid items-end gap-4 sm:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)]">
            <FormField label="Client">
              <input
                name="client_name"
                required
                defaultValue={values.client_name}
                className={field}
                placeholder="Linden Kitchens Ltd"
              />
            </FormField>
            <span className="hidden pb-2.5 text-sm text-ink-faint sm:block" aria-hidden>
              v
            </span>
            <FormField label={dismissal ? "Employer" : "Counterparty"}>
              <input
                name="counterparty"
                required
                defaultValue={values.counterparty}
                className={field}
                placeholder="Stoneway Surfaces Ltd"
              />
            </FormField>
          </div>
        </Section>

        <Section title="The dispute" note={
            dismissal
              ? "The dates set the tribunal time limit and whether the client worked there long enough."
              : "The breach date drives the limitation check. The account is evidence in its own right."
          }
        >
          {dismissal ? (
            <div className="grid items-end gap-x-4 gap-y-5 sm:grid-cols-2">
              <FormField label="Employment started" hint="Leave blank if unknown.">
                <DateField plain name="employment_started" defaultValue={values.employment_started ?? undefined} />
              </FormField>
              <FormField label="Employment ended" hint="The day notice ran out, or the day itself if none was given.">
                <DateField key="ended" plain allowFuture name="breach_date" defaultValue={values.breach_date ?? undefined} />
              </FormField>
              <FormField label="Acas contacted" optional hint="Early conciliation pauses the time limit.">
                <DateField plain name="acas_from" defaultValue={values.acas_from ?? undefined} />
              </FormField>
              <FormField label="Acas certificate received" optional hint="Leave blank if it hasn't arrived.">
                <DateField plain name="acas_to" defaultValue={values.acas_to ?? undefined} />
              </FormField>
            </div>
          ) : (
            <FormField label="Date of alleged breach" hint="Used to check the limitation period. Leave blank if unknown.">
              <DateField key="breach" name="breach_date" defaultValue={values.breach_date ?? undefined} />
            </FormField>
          )}
          <FormField label="What happened?" hint="The client's account, in their own words.">
            <textarea
              name="description"
              required
              rows={8}
              defaultValue={values.description}
              onChange={(e) => setWords(countWords(e.target.value))}
              className={field}
            />
          </FormField>
          <div className="-mt-3 flex flex-wrap items-start justify-between gap-3">
            <ul className="grid gap-x-6 gap-y-1 text-xs text-ink-soft sm:grid-cols-2">
              {PROMPTS[claim].map((p) => (
                <li key={p} className="flex gap-1.5">
                  <span aria-hidden className="text-ink-faint">
                    –
                  </span>
                  {p}
                </li>
              ))}
            </ul>
            <span className="text-xs text-ink-faint tabular-nums" aria-live="polite">
              {words} {words === 1 ? "word" : "words"}
            </span>
          </div>
        </Section>

        {error && (
          <p role="alert" className="mx-6 mb-4 rounded-md bg-bad-tint px-3 py-2 text-sm text-bad">
            {error}
          </p>
        )}
        <div className="flex justify-end gap-3 border-t border-line-soft px-6 py-4">
          <button type="button" onClick={() => router.push("/cases")} className={btn.secondary}>
            Cancel
          </button>
          <button disabled={saving} className={btn.primary}>
            {saving && <Spinner />}
            {saving ? "Creating…" : "Create case"}
          </button>
        </div>
      </form>

      <aside className="space-y-4">
        <section className="rounded-lg border bg-white p-5 text-sm">
          <h2 className="font-medium">What happens next</h2>
          <ol className="mt-3 list-decimal space-y-2 pl-4 text-ink-soft">
            <li>Upload the {dismissal ? "contract, dismissal letter, payslips" : "contract, correspondence"} and any evidence of loss.</li>
            <li>Run the assessment. Facts are extracted with quotes from your documents.</li>
            <li>Review and record your decision. Nothing is final until you do.</li>
          </ol>
        </section>
        <p className="rounded-lg bg-warn-tint px-4 py-3 text-xs leading-relaxed text-warn">
          This is a demo. Use fictional details only, never real client information.
        </p>
      </aside>
    </div>
  );
}
