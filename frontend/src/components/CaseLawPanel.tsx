"use client";

import { CircleAlert, ExternalLink, Plus, RefreshCw, Search, ShieldCheck, Trash2 } from "lucide-react";
import { useState } from "react";
import FormField from "@/components/FormField";
import { btn, Card, field, Spinner } from "@/components/ui";
import { api, type Assessment, type Case, type Judgment } from "@/lib/api";
import { longDate, parseISODate } from "@/lib/limitation";

const FIND_CASE_LAW = "https://caselaw.nationalarchives.gov.uk";
const searchUrl = (q: string) => `${FIND_CASE_LAW}/search?${new URLSearchParams({ query: q })}`;

/** "Sale of Goods Act 1979, s.14" -> "Sale of Goods Act 1979" "section 14", as exact phrases. */
function searchTerms(citation: string) {
  const m = citation.match(/^(.*), s\.(.+)$/);
  return m ? `"${m[1]}" "section ${m[2]}"` : `"${citation}"`;
}

const SMALL = "inline-flex items-center gap-1 text-ink-soft hover:text-ink disabled:opacity-60";

function JudgmentRow({
  judgment: j,
  busy,
  onCheck,
  onRemove,
}: {
  judgment: Judgment;
  busy: boolean;
  onCheck: () => void;
  onRemove: () => void;
}) {
  const link = j.paragraph_id ? `${j.url}#${j.paragraph_id}` : j.url;
  return (
    <li className="py-5 first:pt-1">
      <a href={link} target="_blank" rel="noreferrer" className="font-medium underline-offset-2 hover:underline">
        {j.title}
      </a>
      <p className="mt-0.5 text-xs text-ink-soft">
        {[j.citation, j.court, j.decided && longDate(parseISODate(j.decided))].filter(Boolean).join(", ")}
      </p>
      {j.note && <p className="mt-2.5 text-sm leading-relaxed">{j.note}</p>}
      <blockquote className="mt-2.5 font-serif text-[15px] leading-relaxed">
        {j.verified ? <mark>{j.quote}</mark> : <span className="text-ink-soft">{j.quote}</span>}
      </blockquote>
      <div className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs">
        {j.verified ? (
          <span className="inline-flex items-center gap-1 font-medium text-ok">
            <ShieldCheck size={14} aria-hidden />
            {j.paragraph ? `found word for word in paragraph ${j.paragraph}` : "found word for word"}
          </span>
        ) : (
          <span className="inline-flex items-center gap-1 rounded bg-bad-tint px-1.5 py-0.5 font-medium text-bad">
            <CircleAlert size={13} aria-hidden />
            not in the current version of the judgment
          </span>
        )}
        <span className="text-ink-faint">Checked {longDate(new Date(j.checked_at))}</span>
        <button type="button" disabled={busy} onClick={onCheck} aria-label={`Check ${j.title} again`} className={SMALL}>
          <RefreshCw size={13} aria-hidden />
          Check again
        </button>
        <button type="button" disabled={busy} onClick={onRemove} aria-label={`Remove ${j.title}`} className={SMALL}>
          <Trash2 size={13} aria-hidden />
          Remove
        </button>
      </div>
    </li>
  );
}

/**
 * Judgments the solicitor chose. The app never searches or reads judgments itself: the Find Case
 * Law licence doesn't allow that without permission. It links out, then checks the quote given.
 */
export default function CaseLawPanel({
  c,
  assessment,
  onChange,
}: {
  c: Case;
  assessment: Assessment;
  onChange: () => Promise<void>;
}) {
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const suggestions = assessment.sources.filter((s) => s.via === "search").slice(0, 3);

  async function run(fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
      setAdding(false);
    } catch (e) {
      setError(e instanceof Error && e.name === "ApiError" ? e.message : "Something went wrong. Please try again.");
    } finally {
      await onChange(); // a withdrawn judgment is removed even though the check reports an error
      setBusy(false);
    }
  }

  function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const text = (name: string) => String(f.get(name)).trim();
    run(() => api.addJudgment(c.id, { source: text("source"), quote: text("quote"), note: text("note") }));
  }

  return (
    <Card title="Case law" action={<span className="text-xs text-ink-soft">{c.judgments.length} added</span>}>
      {c.judgments.length > 0 && (
        <ul aria-label="Judgments" className="mb-5 divide-y divide-line-soft border-b border-line-soft">
          {c.judgments.map((j) => (
            <JudgmentRow
              key={j.id}
              judgment={j}
              busy={busy}
              onCheck={() => run(() => api.checkJudgment(c.id, j.id))}
              onRemove={() => run(() => api.removeJudgment(c.id, j.id))}
            />
          ))}
        </ul>
      )}

      <p className="text-sm">
        Find a judgment on Find Case Law, then add the passage you rely on. The quote is checked against the judgment
        before it&apos;s saved.
      </p>
      {suggestions.length > 0 && (
        <div className="mt-3">
          <p className="text-xs text-ink-soft">Searches for this case (open in a new tab):</p>
          <ul className="mt-1.5 flex flex-wrap gap-2">
            {suggestions.map((s) => (
              <li key={s.id}>
                <a
                  href={searchUrl(searchTerms(s.citation))}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs hover:border-brand/50 hover:bg-canvas"
                >
                  <Search size={12} aria-hidden className="text-ink-soft" />
                  {s.citation}
                  <ExternalLink size={11} aria-hidden className="text-ink-faint" />
                </a>
              </li>
            ))}
          </ul>
        </div>
      )}

      {adding ? (
        <form onSubmit={onSubmit} className="mt-5 space-y-4 rounded-md border bg-canvas/50 p-4">
          <FormField label="Judgment" hint="A Find Case Law link, or a neutral citation like [2013] EWHC 111 (QB).">
            <input name="source" required maxLength={300} autoFocus className={field} />
          </FormField>
          <FormField label="Quote" hint="Copied exactly, at least 20 characters. Don't use … to skip words.">
            <textarea name="quote" required minLength={20} maxLength={2000} rows={4} className={field} />
          </FormField>
          <FormField label="Why it matters here" optional>
            <textarea name="note" maxLength={1000} rows={2} className={field} />
          </FormField>
          {error && (
            <p role="alert" className="rounded-md bg-bad-tint px-3 py-2 text-sm text-bad">
              {error}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setAdding(false);
                setError(null);
              }}
              className={btn.secondary}
            >
              Cancel
            </button>
            <button disabled={busy} className={btn.primary}>
              {busy && <Spinner />}
              {busy ? "Checking the quote…" : "Check and add"}
            </button>
          </div>
        </form>
      ) : (
        <>
          {error && (
            <p role="alert" className="mt-4 rounded-md bg-bad-tint px-3 py-2 text-sm text-bad">
              {error}
            </p>
          )}
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              setError(null);
              setAdding(true);
            }}
            className={`${btn.secondary} mt-5`}
          >
            <Plus size={15} aria-hidden />
            Add a judgment
          </button>
        </>
      )}

      <p className="mt-5 border-t border-line-soft pt-3 text-xs text-ink-soft">
        No AI finds or reads these judgments. The check confirms the words, not that the judgment supports your point or
        is still good law.
        {c.judgments.length > 0 && (
          <>
            {" "}
            Contains information licensed under the{" "}
            <a
              href={`${FIND_CASE_LAW}/open-justice-licence`}
              target="_blank"
              rel="noreferrer"
              className="underline underline-offset-2"
            >
              Open Justice - Licence v2.0
            </a>
            .
          </>
        )}
      </p>
    </Card>
  );
}
