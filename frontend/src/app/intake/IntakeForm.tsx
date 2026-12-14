"use client";

import { CircleCheck, FileText, Upload, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import DateField from "@/components/DateField";
import { ACCEPT, formatSize } from "@/components/DocumentUpload";
import FormField from "@/components/FormField";
import { btn, field, Spinner } from "@/components/ui";
import { api, type IntakeAnswers, type Matter } from "@/lib/api";

// Mirrors the limits in backend/app/routers/intake.py.
const MAX_FILES = 10;
const MAX_FILE_BYTES = 10 * 1024 * 1024;
const MAX_TOTAL_BYTES = 25 * 1024 * 1024;

const MATTERS: { value: Matter; label: string }[] = [
  { value: "unpaid", label: "I haven't been paid" },
  { value: "goods", label: "Goods were faulty or never arrived" },
  { value: "services", label: "Work was poor or not finished" },
  { value: "ended", label: "They ended the contract early" },
  { value: "dismissed", label: "I lost my job or was forced to resign" },
  { value: "other", label: "Something else" },
];

const DATES = ["breach_date", "employment_started", "acas_from", "acas_to"];
const NO_EMPLOYMENT_DATES = { employment_started: null, acas_from: null, acas_to: null };

const STEPS = ["What happened", "Documents", "About you"];

const EMPTY: Omit<IntakeAnswers, "matter" | "understood"> & { matter: Matter | "" } = {
  matter: "",
  counterparty: "",
  agreed: "",
  went_wrong: "",
  breach_date: null,
  employment_started: null,
  acas_from: null,
  acas_to: null,
  cost: "",
  contacted: "",
  client_name: "",
  contact_name: "",
  contact_email: "",
  contact_phone: "",
};

function fileProblem(f: File): string | null {
  const ext = f.name.slice(f.name.lastIndexOf(".")).toLowerCase();
  if (!ACCEPT.includes(ext)) return `${f.name} isn't a PDF, text or email file.`;
  if (f.size > MAX_FILE_BYTES) return `${f.name} is over the 10 MB limit.`;
  if (f.size === 0) return `${f.name} is empty.`;
  return null;
}

function Files({ files, onChange }: { files: File[]; onChange: (files: File[]) => void }) {
  const [problems, setProblems] = useState<string[]>([]);
  const [dragging, setDragging] = useState(false);

  function add(incoming: File[]) {
    const next = [...files];
    const bad: string[] = [];
    for (const f of incoming) {
      const total = next.reduce((sum, x) => sum + x.size, 0);
      if (next.some((x) => x.name === f.name && x.size === f.size)) continue; // already added
      const problem = fileProblem(f);
      if (problem) bad.push(problem);
      else if (next.length >= MAX_FILES) bad.push(`${f.name} wasn't added: the limit is ${MAX_FILES} files.`);
      else if (total + f.size > MAX_TOTAL_BYTES) bad.push(`${f.name} wasn't added: the limit is 25 MB in total.`);
      else next.push(f);
    }
    setProblems(bad);
    onChange(next);
  }

  return (
    <div className="space-y-3">
      <label
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          add([...e.dataTransfer.files]);
        }}
        className={`flex cursor-pointer flex-col items-center rounded-lg border-2 border-dashed px-4 py-8 text-center transition-colors has-[:focus-visible]:border-brand has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-brand/20 ${
          dragging ? "border-brand bg-brand-tint" : "border-line hover:border-brand/50 hover:bg-canvas/60"
        }`}
      >
        <span className="grid size-10 place-items-center rounded-full bg-brand-tint text-brand">
          <Upload size={18} aria-hidden />
        </span>
        <span className="mt-2 text-sm font-medium">
          Drag files here or <span className="text-brand underline underline-offset-2">browse</span>
        </span>
        <span className="mt-0.5 text-xs text-ink-soft">
          PDF, TXT, MD or EML. Up to {MAX_FILES} files, 10 MB each, 25 MB in total.
        </span>
        <input
          type="file"
          multiple
          accept={ACCEPT.join(",")}
          aria-label="Add documents"
          className="sr-only"
          onChange={(e) => {
            add([...(e.target.files ?? [])]);
            e.target.value = "";
          }}
        />
      </label>

      {problems.length > 0 && (
        <ul role="alert" className="space-y-1 rounded-md bg-bad-tint px-3 py-2 text-sm text-bad">
          {problems.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      )}

      {files.length > 0 && (
        <ul aria-label="Files to send" className="divide-y divide-line-soft rounded-md border">
          {files.map((f) => (
            <li key={`${f.name}-${f.size}`} className="flex items-center gap-3 px-3 py-2.5 text-sm">
              <FileText size={16} className="shrink-0 text-ink-soft" aria-hidden />
              <span className="min-w-0 flex-1 truncate">{f.name}</span>
              <span className="text-xs text-ink-soft tabular-nums">{formatSize(f.size)}</span>
              <button
                type="button"
                onClick={() => onChange(files.filter((x) => x !== f))}
                aria-label={`Remove ${f.name}`}
                className="grid size-7 shrink-0 place-items-center rounded text-ink-soft hover:bg-canvas hover:text-ink"
              >
                <X size={15} aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Sent({ reference, demo, dismissed }: { reference: string; demo: boolean; dismissed: boolean }) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    window.scrollTo({ top: 0 });
    heading.current?.focus();
  }, []);
  return (
    <section className="rounded-lg border bg-white p-6 sm:p-8">
      <CircleCheck size={28} className="text-ok" aria-hidden />
      <h1 ref={heading} tabIndex={-1} className="mt-3 text-2xl font-semibold tracking-tight outline-none">
        We have your details
      </h1>
      <p className="mt-2 text-ink-soft">Your reference is below. Write it down, as we won&apos;t email it to you.</p>
      <p className="mt-4 w-fit rounded-md bg-brand-tint px-4 py-2.5 text-xl font-semibold tracking-wide text-brand">
        {reference}
      </p>
      <h2 className="mt-8 font-medium">What happens next</h2>
      <ol className="mt-2 list-decimal space-y-1.5 pl-5 text-ink-soft">
        <li>Software pulls the key facts out of what you sent.</li>
        <li>A solicitor checks them and decides whether the firm can look into it further.</li>
        <li>If they can, they&apos;ll contact you using the details you gave.</li>
      </ol>
      <p className="mt-6 rounded-md bg-warn-tint px-4 py-3 text-sm text-warn">
        Sending this form doesn&apos;t stop time running on your claim.{" "}
        {dismissed
          ? "Tribunal time limits are short, often three months, and you have to contact Acas before you can claim."
          : "If you have a deadline coming up, speak to a solicitor now."}
      </p>
      {demo && (
        <p className="mt-6 border-t border-line-soft pt-4 text-sm text-ink-soft">
          This is a demo, so nobody will contact you.{" "}
          <Link href="/cases" className="text-brand underline underline-offset-2">
            See it in the firm&apos;s case list
          </Link>
        </p>
      )}
    </section>
  );
}

export default function IntakeForm() {
  const [step, setStep] = useState(0);
  const [answers, setAnswers] = useState(EMPTY);
  const [files, setFiles] = useState<File[]>([]);
  const [demo, setDemo] = useState(true); // assume the public demo, and warn, until the API says otherwise
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reference, setReference] = useState<string | null>(null);
  const dismissed = answers.matter === "dismissed";
  const form = useRef<HTMLFormElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const moved = useRef(false);

  useEffect(() => {
    api
      .health()
      .then((h) => setDemo(h.demo !== false))
      .catch(() => {});
  }, []);

  // Take keyboard and screen reader users to the new step, but not on first load.
  useEffect(() => {
    if (!moved.current) return;
    window.scrollTo({ top: 0 });
    heading.current?.focus();
  }, [step]);

  /** The answers so far, including this step's. Each step is its own set of inputs. */
  function collect() {
    const f = new FormData(form.current!);
    const next = { ...answers };
    for (const key of Object.keys(EMPTY) as (keyof typeof EMPTY)[]) {
      if (!f.has(key)) continue;
      const value = String(f.get(key)).trim();
      Object.assign(next, { [key]: DATES.includes(key) ? value || null : value });
    }
    setAnswers(next);
    return next;
  }

  function go(to: number) {
    moved.current = true;
    setError(null);
    setStep(to);
  }

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const all = collect();
    if (step < STEPS.length - 1) return go(step + 1);
    const website = String(new FormData(e.currentTarget).get("website") ?? "");
    setSending(true);
    setError(null);
    try {
      const other = all.matter === "dismissed" ? {} : NO_EMPLOYMENT_DATES; // left from an earlier choice
      const body = { ...all, ...other, matter: all.matter as Matter, understood: true };
      setReference((await api.submitIntake(body, files, website)).reference);
    } catch (err) {
      setError(err instanceof Error && err.name === "ApiError" ? err.message : "We couldn't send your form. Please try again.");
      setSending(false);
    }
  }

  if (reference) return <Sent reference={reference} demo={demo} dismissed={dismissed} />;

  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Tell us about your dispute</h1>
      <p className="mt-2 text-ink-soft">
        For contract disputes and dismissals in England and Wales. It takes about ten minutes, and a solicitor reviews what you send.
      </p>

      {demo && (
        <p className="mt-5 rounded-md border border-warn/30 bg-warn-tint px-4 py-3 text-sm text-warn">
          <strong className="font-medium">This is a public demo.</strong> Use made-up details only: anyone can see what
          you send. Contact details aren&apos;t saved, and everything is wiped when the demo restarts.
        </p>
      )}

      <ol aria-label="Progress" className="mt-6 flex gap-2">
        {STEPS.map((s, i) => (
          <li key={s} aria-current={i === step ? "step" : undefined} className="flex-1 text-xs sm:text-sm">
            <span aria-hidden className={`block h-1.5 rounded-full ${i <= step ? "bg-brand" : "bg-line"}`} />
            <span className={`mt-1.5 block ${i === step ? "font-medium text-ink" : "text-ink-soft"}`}>
              {i + 1}. {s}
            </span>
          </li>
        ))}
      </ol>

      <form ref={form} onSubmit={onSubmit} className="mt-6 rounded-lg border bg-white">
        <div key={step} className="space-y-6 p-5 sm:p-7">
          <h2 ref={heading} tabIndex={-1} className="text-lg font-medium outline-none">
            {STEPS[step]}
          </h2>

          {step === 0 && (
            <>
              <fieldset>
                <legend className="text-sm font-medium">What is it about?</legend>
                <div className="mt-2 space-y-2">
                  {MATTERS.map((m) => (
                    <label
                      key={m.value}
                      className="flex cursor-pointer items-center gap-3 rounded-md border px-3.5 py-2.5 text-sm hover:bg-canvas has-[:checked]:border-brand has-[:checked]:bg-brand-tint"
                    >
                      <input
                        type="radio"
                        name="matter"
                        value={m.value}
                        required
                        checked={answers.matter === m.value}
                        onChange={() => setAnswers((a) => ({ ...a, matter: m.value }))}
                        className="size-4 accent-brand"
                      />
                      {m.label}
                    </label>
                  ))}
                </div>
              </fieldset>
              <FormField
                label={dismissed ? "Who did you work for?" : "Who is the dispute with?"}
                hint={dismissed ? "The employer named on your contract or payslip." : "The person or company on the other side."}
              >
                <input name="counterparty" required maxLength={150} defaultValue={answers.counterparty} className={field} />
              </FormField>
              <FormField
                label={dismissed ? "What was your job?" : "What was agreed?"}
                hint={dismissed ? "Your role, your pay, and whether you were an employee." : "What each side promised, the price, and roughly when."}
              >
                <textarea name="agreed" required maxLength={5000} rows={4} defaultValue={answers.agreed} className={field} />
              </FormField>
              <FormField
                label={dismissed ? "How did it end?" : "What went wrong?"}
                hint={dismissed ? "The reason they gave, and any warning or meeting beforehand." : "Use your own words. Include dates and amounts if you know them."}
              >
                <textarea
                  name="went_wrong"
                  required
                  maxLength={5000}
                  rows={5}
                  defaultValue={answers.went_wrong}
                  className={field}
                />
              </FormField>
              {dismissed ? (
                <div className="grid items-end gap-x-4 gap-y-6 sm:grid-cols-2">
                  <FormField label="When did you start?" hint="Leave it blank if you're not sure." optional>
                    <DateField name="employment_started" plain defaultValue={answers.employment_started ?? undefined} />
                  </FormField>
                  <FormField label="When was your last day?" hint="If you're working your notice, when it ends." optional>
                    <DateField
                      key="ended"
                      name="breach_date"
                      plain
                      allowFuture
                      defaultValue={answers.breach_date ?? undefined}
                    />
                  </FormField>
                  <FormField label="When did you contact Acas?" hint="Leave it blank if you haven't." optional>
                    <DateField name="acas_from" plain defaultValue={answers.acas_from ?? undefined} />
                  </FormField>
                  <FormField label="When did the Acas certificate arrive?" hint="Leave it blank if it hasn't." optional>
                    <DateField name="acas_to" plain defaultValue={answers.acas_to ?? undefined} />
                  </FormField>
                </div>
              ) : (
                <FormField label="When did it go wrong?" hint="Your best estimate. Leave it blank if you're not sure." optional>
                  <DateField key="breach" name="breach_date" plain defaultValue={answers.breach_date ?? undefined} />
                </FormField>
              )}
              <FormField label="What has it cost you?" hint={dismissed ? "Pay lost so far, and any new work." : "Money lost, or what it will take to put right."} optional>
                <textarea name="cost" maxLength={2000} rows={2} defaultValue={answers.cost} className={field} />
              </FormField>
              <FormField
                label={dismissed ? "Did you appeal or complain?" : "Have you raised it with them?"}
                hint="What you said, and what they said back."
                optional>
                <textarea name="contacted" maxLength={2000} rows={3} defaultValue={answers.contacted} className={field} />
              </FormField>
            </>
          )}

          {step === 1 && (
            <>
              <div className="text-sm text-ink-soft">
                <p>Documents make the biggest difference. If you have them, add:</p>
                <ul className="mt-2 list-disc space-y-1 pl-5">
                  <li>{dismissed ? "your contract of employment or offer letter" : "the contract, order or quote you agreed"}</li>
                  <li>
                    {dismissed ? "the dismissal letter, and any warnings or texts" : "emails or letters between you and the other side"}
                    , including ones you disagree with
                  </li>
                  <li>{dismissed ? "recent payslips" : "invoices, receipts or reports showing what it cost"}</li>
                </ul>
                <p className="mt-2">No documents to hand? You can carry on without them.</p>
              </div>
              <Files files={files} onChange={setFiles} />
            </>
          )}

          {step === 2 && (
            <>
              <FormField label="Who has the claim?" hint="Your business name, or your own name if it's personal.">
                <input
                  name="client_name"
                  required
                  maxLength={200}
                  autoComplete="organization"
                  defaultValue={answers.client_name}
                  className={field}
                />
              </FormField>
              <FormField label="Your name">
                <input
                  name="contact_name"
                  required
                  maxLength={200}
                  autoComplete="name"
                  defaultValue={answers.contact_name}
                  className={field}
                />
              </FormField>
              <div className="grid gap-6 sm:grid-cols-2">
                <FormField label="Email">
                  <input
                    name="contact_email"
                    type="email"
                    required
                    maxLength={254}
                    pattern="[^@\s]+@[^@\s]+\.[^@\s]+"
                    title="Enter an email address like name@example.com"
                    autoComplete="email"
                    defaultValue={answers.contact_email}
                    className={field}
                  />
                </FormField>
                <FormField label="Phone" optional>
                  <input
                    name="contact_phone"
                    type="tel"
                    maxLength={40}
                    autoComplete="tel"
                    defaultValue={answers.contact_phone}
                    className={field}
                  />
                </FormField>
              </div>

              {/* Hidden from people; a bot that fills it in is ignored by the API. */}
              <div aria-hidden="true" className="absolute -left-[9999px]">
                <label>
                  Website
                  <input name="website" tabIndex={-1} autoComplete="off" />
                </label>
              </div>

              <div className="rounded-md bg-canvas px-4 py-4 text-sm">
                <p className="font-medium">Before you send</p>
                <ul className="mt-2 list-disc space-y-1 pl-5 text-ink-soft">
                  <li>This isn&apos;t legal advice, and sending it doesn&apos;t make you a client of the firm.</li>
                  <li>Software helps pull out the facts. A solicitor makes every decision.</li>
                  <li>Time limits on your claim keep running.</li>
                </ul>
                <label className="mt-4 flex cursor-pointer items-start gap-3">
                  <input type="checkbox" name="understood" required className="mt-0.5 size-4 accent-brand" />
                  <span>I understand, and I&apos;m happy for the firm to use what I send to look at my dispute.</span>
                </label>
              </div>
            </>
          )}
        </div>

        {error && (
          <p role="alert" className="mx-5 mb-4 rounded-md bg-bad-tint px-3 py-2 text-sm text-bad sm:mx-7">
            {error}
          </p>
        )}

        <div className="flex items-center justify-between gap-3 border-t border-line-soft px-5 py-4 sm:px-7">
          {step > 0 ? (
            <button
              type="button"
              disabled={sending}
              onClick={() => {
                collect();
                go(step - 1);
              }}
              className={btn.secondary}
            >
              Back
            </button>
          ) : (
            <span />
          )}
          <button disabled={sending} className={btn.primary}>
            {sending && <Spinner />}
            {step < STEPS.length - 1 ? "Continue" : sending ? "Sending…" : "Send to the firm"}
          </button>
        </div>
      </form>
    </>
  );
}
