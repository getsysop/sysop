// Positive fixture: every call here MUST be flagged by window-open-noopener.
declare const url: string;
declare const feats: string;

export function bad() {
  // 1. no arguments at all
  // ruleid: window-open-noopener
  window.open();
  // 2. url only — no options, so no redirect guard
  // ruleid: window-open-noopener
  window.open(url);
  // 3. url + target, still no features string
  // ruleid: window-open-noopener
  window.open(url, '_blank');
  // 4. features string that omits noopener
  // ruleid: window-open-noopener
  window.open(url, '_blank', 'noreferrer,width=400');
  // 5. features passed as a variable — the rule cannot see through the
  //    binding, and flagging is the safe direction
  // ruleid: window-open-noopener
  window.open(url, '_blank', feats);
  // 6. the wrapped-call shape the per-line grep twin structurally cannot judge
  // ruleid: window-open-noopener
  window.open(
    url,
    '_blank',
    'width=400,height=300',
  );
}

// Round finding: `noopener` as a SUBSTRING is not `noopener` as a token.
// Both of these are unsafe and both passed the bare-substring form.
export function substringNotToken(u: string) {
  // ruleid: window-open-noopener
  window.open(u, '_blank', 'width=200,noopenerX');
  // ruleid: window-open-noopener
  window.open(u, '_blank', 'my-noopener-thing');
}

// A false value: the spec reads `noopener=0` and `noopener=no` as off.
export function falseValue(u: string) {
  // ruleid: window-open-noopener
  window.open(u, '_blank', 'noopener=0');
  // ruleid: window-open-noopener
  window.open(u, '_blank', 'noopener=no');
  // ruleid: window-open-noopener
  window.open(u, '_blank', 'noopener = 0');
  // ruleid: window-open-noopener — `x.noopener` is a different feature name
  window.open(u, '_blank', 'x.noopener');
}

// Other spellings of the same global call.
export function otherReceivers(u: string) {
  // ruleid: window-open-noopener
  open(u, '_blank');
  // ruleid: window-open-noopener
  globalThis.open(u, '_blank');
  // ruleid: window-open-noopener
  self.open(u);
  const w = window;
  // ruleid: window-open-noopener
  w.open(u, '_blank');
}

// An unsafe call nested inside another call is still judged on its own.
declare function useCallback(f: () => void, deps: unknown[]): () => void;
export const shareBad = useCallback(() => {
  // ruleid: window-open-noopener
  window.open(url, '_blank');
}, []);

// After `=`, `noopener` is another feature's VALUE and sets nothing; and the
// remaining false spellings.
export function valuePosition(u: string) {
  // ruleid: window-open-noopener
  window.open(u, '_blank', 'x=noopener');
  // ruleid: window-open-noopener
  window.open(u, '_blank', 'noreferrer = noopener');
  // ruleid: window-open-noopener
  window.open(u, '_blank', 'noopener=false');
  // ruleid: window-open-noopener
  window.open(u, '_blank', 'noopener=-0');
}

// The receiver however it is spelled, a chain reported once, and more
// value-position and false spellings.
export function spellings(u: string) {
  // ruleid: window-open-noopener
  (window).open(u, '_blank');
  // ruleid: window-open-noopener
  (window as Window).open(u, '_blank');
  // ruleid: window-open-noopener
  window
    .open(u, '_blank');
  const w = window;
  // ruleid: window-open-noopener
  w.open(u)?.focus();
  // ruleid: window-open-noopener
  window.open(u, '_blank', 'rel=noopener');
  // ruleid: window-open-noopener
  window.open(u, '_blank', 'noopener=noopener');
  // ruleid: window-open-noopener
  window.open(u, '_blank', 'x= noopener');
}

export function moreSpellings(u: string) {
  // ruleid: window-open-noopener — a value after `=` and a run of spaces
  window.open(u, '_blank', 'x=  noopener');
  // ruleid: window-open-noopener — a chain off the global is one call
  window.open(u)?.focus();
}

export function roundTwo(u: string) {
  // ruleid: window-open-noopener — a features argument split across lines is read whole
  window.open(u, '_blank',
    'width=200,' +
    'height=100');
  // ruleid: window-open-noopener — optional call on the receiver
  window?.open(u);
  // ruleid: window-open-noopener
  globalThis?.open(u, '_blank');
  // ruleid: window-open-noopener — the callee in parentheses
  (window.open)(u);
  // ruleid: window-open-noopener — a chain off the global `self` is one call
  self.open(u)?.focus();
}
