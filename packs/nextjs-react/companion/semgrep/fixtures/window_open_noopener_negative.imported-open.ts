// Negative fixture: a module that imports or requires a name `open` is not
// calling window.open when it calls `open(...)`.
import { readFile, open } from "node:fs/promises";

export async function readHandle(path: string) {
  const fd = await open(path, "r");
  return [fd, await readFile(path, "utf8")];
}
