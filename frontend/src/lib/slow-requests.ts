// Tracks reads from the API that are taking a long time, so the app can say the
// demo is waking up rather than leave a skeleton that looks stuck.

export const SLOW_AFTER_MS = 5000;

let slow = 0;
const listeners = new Set<() => void>();

function emit() {
  listeners.forEach((listener) => listener());
}

export function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export const isSlow = () => slow > 0;

/** Wraps a request; while it runs past SLOW_AFTER_MS, isSlow() is true. */
export async function trackSlow<T>(promise: Promise<T>): Promise<T> {
  let counted = false;
  const timer = setTimeout(() => {
    counted = true;
    slow += 1;
    emit();
  }, SLOW_AFTER_MS);
  try {
    return await promise;
  } finally {
    clearTimeout(timer);
    if (counted) {
      slow -= 1;
      emit();
    }
  }
}
