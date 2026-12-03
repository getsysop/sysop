// Negative fixture: the npm `open` package's default import is not window.open.
import open from "open";

export async function launch(u: string) {
  await open(u, { wait: true });
}
