// Positive fixture: importing a name `open` exempts only the bare `open(...)`
// call. window.open in the same module is still judged.
import { open } from "node:fs/promises";

export async function both(path: string, u: string) {
  const fd = await open(path, "r");
  // ruleid: window-open-noopener
  window.open(u, '_blank');
  // ruleid: window-open-noopener
  globalThis.open(u, '_blank', 'noopener=0');
  return fd;
}
