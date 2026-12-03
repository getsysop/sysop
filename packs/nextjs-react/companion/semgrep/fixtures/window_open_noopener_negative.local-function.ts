// Negative fixture: a local function named `open`, declared before its call.
function open(a: string, b: string): string {
  return a + b;
}

export const joined = open("a", "b");
