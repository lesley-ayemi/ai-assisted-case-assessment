// Runs once when the Next.js server starts. On Render's free plan both services
// sleep when idle, and the API would otherwise only start waking once a page in
// the browser asks it for data. Pinging it here makes the two wake-ups overlap.
export async function register() {
  if (process.env.NEXT_RUNTIME !== "nodejs") return;
  const api = process.env.NEXT_PUBLIC_API_URL;
  if (!api) return;
  // Don't await: the server shouldn't wait for the API to start serving pages.
  fetch(`${api}/health`, { cache: "no-store" }).catch(() => {});
}
