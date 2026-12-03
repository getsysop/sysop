// Negative fixture: the CommonJS spelling of an imported `open`.
const { open } = require("fs/promises");

export async function readHandle(path: string) {
  return open(path, "w+");
}
