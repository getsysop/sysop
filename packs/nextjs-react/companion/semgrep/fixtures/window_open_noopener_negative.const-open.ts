// Negative fixture: a `const` named `open` — here the npm package, required.
const open = require("open");

export function launch(u: string) {
  return open(u, { wait: true });
}
