import { CircleCheck, CircleDashed, CircleX } from "lucide-react";
import { Card, Pill, TRIAGE_BAND } from "@/components/ui";
import type { Triage } from "@/lib/api";

const REASON = {
  shown: { label: "Shown", icon: CircleCheck, color: "text-ok" },
  gap: { label: "Gap", icon: CircleDashed, color: "text-warn" },
  against: { label: "Against", icon: CircleX, color: "text-bad" },
};

/** The merit triage band and the reasons for it. Mirrors backend/app/services/triage.py. */
export default function TriagePanel({ triage }: { triage: Triage }) {
  const band = TRIAGE_BAND[triage.band];
  return (
    <Card title="Merit triage" action={<Pill tone={band.tone}>{band.label}</Pill>}>
      <p className="font-medium">
        {triage.evidenced} of {triage.total} claim elements have verified evidence in the documents
      </p>
      <p className="mt-1 text-sm text-ink-soft">{band.meaning}</p>

      <ul aria-label="Reasons for the triage band" className="mt-4 space-y-2 text-sm">
        {triage.reasons.map((r) => {
          const { label, icon: Icon, color } = REASON[r.kind];
          return (
            <li key={r.text} className="flex gap-2.5">
              <Icon size={16} className={`mt-0.5 shrink-0 ${color}`} aria-hidden />
              <span>
                <span className="sr-only">{label}: </span>
                {r.text}
              </span>
            </li>
          );
        })}
      </ul>

      <p className="mt-4 border-t border-line-soft pt-3 text-xs text-ink-soft">
        A fixed rule based on the evidence supplied so far. Evidence that helps the other side never raises the band, but
        weighing it is for the solicitor. Not a prediction of outcome.
      </p>
    </Card>
  );
}
