"use client";

import { useSyncExternalStore } from "react";
import { isSlow, subscribe } from "@/lib/slow-requests";
import { Spinner } from "./ui";

/** Shown while a read from the API has taken over five seconds (usually a cold start). */
export function WakeNotice() {
  const slow = useSyncExternalStore(subscribe, isSlow, () => false);
  if (!slow) return null;
  return (
    <div
      role="status"
      className="flex items-center justify-center gap-2.5 border-b border-warn/20 bg-warn-tint px-4 py-2 text-sm text-warn"
    >
      <Spinner />
      <span>
        <span className="font-medium">Waking up the demo.</span> It sleeps when nobody is
        using it, so the first visit takes about a minute.
      </span>
    </div>
  );
}
