"use client";

import { useState } from "react";
import FormField from "@/components/FormField";
import { btn, Card, field, Pill, Spinner } from "@/components/ui";
import { api, type Case, type ClaimValueIn, type MoneyLine, type Outcome, type Track } from "@/lib/api";
import { longDate, parseISODate } from "@/lib/limitation";

const TRACKS: Record<Track, string> = {
  small: "Small claims track",
  fast: "Fast track",
  intermediate: "Intermediate track",
  multi: "Multi-track",
  tribunal: "Employment tribunal",
};

function money(n: number) {
  const pence = Number.isInteger(n) ? 0 : 2;
  return n.toLocaleString("en-GB", {
    style: "currency",
    currency: "GBP",
    minimumFractionDigits: pence,
    maximumFractionDigits: pence,
  });
}

const range = (low: number, high: number) => (low === high ? money(low) : `${money(low)} to ${money(high)}`);

function outcomeText({ low, high }: Outcome) {
  if (low < 0 && high > 0) return `Between ${money(-low)} out of pocket and ${money(high)} ahead`;
  if (low >= 0) return `${range(low, high)} left for the client`;
  return `${range(-high, -low)} out of pocket`;
}

/** Accepts "18,500" and "£18,500.00". Null for a blank field, NaN for anything else. */
function parseMoney(raw: FormDataEntryValue | null): number | null {
  const s = String(raw ?? "").replace(/[£,\s]/g, "");
  if (!s) return null;
  return /^\d+(\.\d{1,2})?$/.test(s) ? Number(s) : NaN;
}

function Lines({ lines }: { lines: MoneyLine[] }) {
  return lines.map((l) => (
    <div key={l.label} className="py-3">
      <div className="flex flex-wrap justify-between gap-x-4">
        <dt>{l.label}</dt>
        <dd className="font-medium tabular-nums">{range(l.low, l.high)}</dd>
      </div>
      {l.note && <dd className="mt-0.5 text-xs text-ink-soft">{l.note}</dd>}
    </div>
  ));
}

/** What the claim could be worth and cost. The sums are done by the API (backend/app/services/value.py). */
export default function ValuePanel({ c, onChange }: { c: Case; onChange: () => Promise<unknown> }) {
  const [editing, setEditing] = useState(false);
  const v = c.value;

  if (editing)
    return (
      <Card title="Value and cost">
        <ValueForm
          c={c}
          onCancel={() => setEditing(false)}
          onSaved={async () => {
            await onChange();
            setEditing(false);
          }}
        />
      </Card>
    );

  if (!v)
    return (
      <Card title="Value and cost">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <p className="max-w-md text-sm text-ink-soft">
            {c.claim_type === "unfair_dismissal"
              ? "Enter the client's pay and losses to see the likely awards and what a tribunal claim could cost."
              : "Enter the amount claimed to see the court track, the fees and the costs at stake."}
          </p>
          <button type="button" onClick={() => setEditing(true)} className={btn.secondary}>
            Add figures
          </button>
        </div>
      </Card>
    );

  const e = v.estimate;
  return (
    <Card
      title="Value and cost"
      action={
        <button
          type="button"
          onClick={() => setEditing(true)}
          className="text-sm text-brand underline underline-offset-2"
        >
          Edit figures
        </button>
      }
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-sm text-ink-soft">
            {c.claim_type === "unfair_dismissal" ? "Awards if the claim succeeds in full" : "Amount claimed"}
          </p>
          <p className="text-2xl font-semibold tabular-nums">{money(e.worth)}</p>
        </div>
        <Pill tone="brand">{TRACKS[e.track]}</Pill>
      </div>

      <dl className="mt-4 divide-y divide-line-soft border-t border-line-soft text-sm">
        <Lines lines={e.worth_lines} />
        <Lines lines={e.cost_lines} />
        {v.own_costs !== null && (
          <Lines
            lines={[
              { label: "Own legal costs to trial", low: v.own_costs, high: v.own_costs, note: "The firm's estimate." },
            ]}
          />
        )}
      </dl>

      {e.outcomes.length > 0 ? (
        <dl aria-label="What the client is left with" className="mt-2 grid gap-3 sm:grid-cols-2">
          {e.outcomes.map((o) => (
            <div key={o.result} className="rounded-md bg-canvas px-4 py-3">
              <dt className="text-sm text-ink-soft">
                {o.result === "win" ? "If the claim wins at trial" : "If it loses at trial"}
              </dt>
              <dd className={`mt-0.5 font-medium tabular-nums ${o.low >= 0 ? "text-ok" : "text-bad"}`}>
                {outcomeText(o)}
              </dd>
            </div>
          ))}
        </dl>
      ) : (
        v.own_costs === null && (
          <p className="mt-2 rounded-md bg-canvas px-4 py-3 text-sm text-ink-soft">
            {e.track === "multi"
              ? "Add the firm's expected costs to compare them with the value."
              : "Add the firm's expected costs to see what winning or losing would leave."}
          </p>
        )
      )}

      <ul aria-label="What these figures leave out" className="mt-4 list-disc space-y-1 pl-5 text-sm text-ink-soft">
        {e.notes.map((n) => (
          <li key={n}>{n}</li>
        ))}
      </ul>

      <p className="mt-4 border-t border-line-soft pt-3 text-xs text-ink-soft">
        Worked out from the solicitor&apos;s figures and amounts published at {longDate(parseISODate(e.rates_checked))}.
        No AI is used. It doesn&apos;t say how likely the claim is to succeed.
      </p>
    </Card>
  );
}

function ValueForm({ c, onCancel, onSaved }: { c: Case; onCancel: () => void; onSaved: () => Promise<void> }) {
  const dismissal = c.claim_type === "unfair_dismissal";
  const v = c.value;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save(ev: React.FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    const form = new FormData(ev.currentTarget);
    const amount = parseMoney(form.get("amount"));
    const own_costs = parseMoney(form.get("own_costs"));
    const weekly_pay = dismissal ? parseMoney(form.get("weekly_pay")) : null;
    if ([amount, own_costs, weekly_pay].some(Number.isNaN)) {
      setError("Enter amounts in pounds, such as 18,500 or 615.38");
      return;
    }
    const body: ClaimValueIn = {
      amount: amount ?? 0,
      own_costs,
      is_debt: !dismissal && form.get("kind") === "debt",
      weekly_pay,
      age: dismissal ? Number(form.get("age")) : null,
    };
    setBusy(true);
    setError(null);
    try {
      await api.setValue(c.id, body);
      await onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't save the figures");
      setBusy(false);
    }
  }

  const amountProps = { inputMode: "decimal" as const, autoComplete: "off", className: field };
  return (
    <form onSubmit={save} className="space-y-5">
      <div className="grid items-end gap-x-4 gap-y-5 sm:grid-cols-2">
        {dismissal && (
          <>
            <FormField label="Weekly pay (£)" hint="Before tax. For a yearly salary, divide by 52.">
              <input name="weekly_pay" required defaultValue={v?.weekly_pay ?? ""} {...amountProps} />
            </FormField>
            <FormField label="Age when employment ended" hint="The basic award depends on it.">
              <input
                name="age"
                type="number"
                required
                min={13}
                max={100}
                defaultValue={v?.age ?? ""}
                className={field}
              />
            </FormField>
          </>
        )}
        <FormField
          label={dismissal ? "Pay and benefits lost (£)" : "Amount claimed (£)"}
          hint={dismissal ? "After tax, less what they've earned since." : "Without interest or costs."}
        >
          <input name="amount" required defaultValue={v?.amount ?? ""} {...amountProps} />
        </FormField>
        <FormField label="Own legal costs to trial (£)" hint="What the firm expects to charge." optional>
          <input name="own_costs" defaultValue={v?.own_costs ?? ""} {...amountProps} />
        </FormField>
      </div>

      {!dismissal && (
        <fieldset>
          <legend className="text-sm font-medium">What is being claimed?</legend>
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            {[
              { value: "debt", label: "A debt", hint: "An agreed price that wasn't paid." },
              { value: "damages", label: "Damages", hint: "Loss caused by the breach." },
            ].map((k) => (
              <label
                key={k.value}
                className="flex cursor-pointer gap-3 rounded-md border px-3.5 py-2.5 text-sm hover:bg-canvas has-[:checked]:border-brand has-[:checked]:bg-brand-tint"
              >
                <input
                  type="radio"
                  name="kind"
                  value={k.value}
                  required
                  defaultChecked={v ? v.is_debt === (k.value === "debt") : false}
                  className="mt-0.5 size-4 accent-brand"
                />
                <span>
                  {k.label}
                  <span className="block text-xs text-ink-soft">{k.hint}</span>
                </span>
              </label>
            ))}
          </div>
        </fieldset>
      )}

      {error && (
        <p role="alert" className="text-sm text-bad">
          {error}
        </p>
      )}
      <div className="flex gap-2">
        <button type="submit" disabled={busy} className={btn.primary}>
          {busy && <Spinner />}
          Save figures
        </button>
        <button type="button" onClick={onCancel} disabled={busy} className={btn.secondary}>
          Cancel
        </button>
      </div>
    </form>
  );
}
