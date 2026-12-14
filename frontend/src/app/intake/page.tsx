import Link from "next/link";
import { WakeNotice } from "@/components/WakeNotice";
import { PRODUCT_NAME } from "@/lib/product";
import IntakeForm from "./IntakeForm";

export const metadata = {
  title: `Tell us about your dispute | ${PRODUCT_NAME}`,
  description: "Answer a few questions and send your documents so a solicitor can look at your contract dispute or dismissal.",
};

/** The public client form. Outside the (app) group, so it never shows the firm's case list. */
export default function IntakePage() {
  return (
    <div className="min-h-screen bg-canvas">
      <header className="border-b bg-white">
        <div className="mx-auto flex h-14 max-w-2xl items-center px-5">
          <Link href="/" className="flex items-center gap-2.5">
            <span
              aria-hidden
              className="grid size-8 place-items-center rounded-md bg-ink font-serif text-lg leading-none text-white"
            >
              &sect;
            </span>
            <span className="text-[15px] font-semibold tracking-tight">{PRODUCT_NAME}</span>
          </Link>
        </div>
      </header>
      <WakeNotice />
      <main className="mx-auto max-w-2xl px-5 py-8 sm:py-12">
        <IntakeForm />
      </main>
    </div>
  );
}
