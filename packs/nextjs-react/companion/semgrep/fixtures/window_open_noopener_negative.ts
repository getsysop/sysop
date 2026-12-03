// Negative fixture: nothing here may be flagged by window-open-noopener.
declare const url: string;

export function good() {
  window.open(url, '_blank', 'noopener,noreferrer');
  window.open(url, '_blank', 'noopener');
  window.open(url, '_blank', 'width=400,noopener,height=300');
  // The wrapped-call shape, safely spelled — the per-line grep twin reports
  // this one as a finding and needs a hand-written waiver; the AST rule does
  // not, which is the whole reason this rule exists alongside it.
  window.open(
    url,
    '_blank',
    'noopener,noreferrer',
  );
}

// A comment mentioning window-open-noopener and the word noopener must not
// change any verdict above.

// The spec lowercases names and values, separates on whitespace, `=` and `,`,
// and reads an empty value, `yes`, `true` or a non-zero integer as on.
export function trueValues(u: string) {
  window.open(u, '_blank', 'NOOPENER');
  window.open(u, '_blank', 'noopener noreferrer');
  window.open(u, '_blank', 'noopener=1');
  window.open(u, '_blank', 'noopener=yes,noreferrer');
  window.open(u, '_blank', 'width=200,noopener');
  window.open(u, '_blank', 'noopener=');
}

// Every receiver the rule matches, safely spelled.
export function otherReceiversSafe(u: string) {
  open(u, '_blank', 'noopener');
  globalThis.open(u, '_blank', 'noopener,noreferrer');
  self.open(u, '_blank', 'noopener');
  const w = window;
  w.open(u, '_blank', 'noopener');
  // Not window.open: a zero-argument call, a method on another object.
  open();
  document.open();
}

// A safe call nested inside another call: the arity check must judge the
// window.open, not the call around it.
declare function useCallback(f: () => void, deps: unknown[]): () => void;
declare function wrap(f: () => void): void;
export const share = useCallback(() => {
  window.open(url, '_blank', 'noopener,noreferrer');
}, []);
export const later = new Promise((resolve) => {
  globalThis.open(url, '_blank', 'noopener');
  resolve(url);
});
wrap(() => open(url, '_blank', 'noopener'));
wrap(() => { const w = window; w.open(url, '_blank', 'noopener'); });

export function moreTrueValues(u: string) {
  window.open(u, '_blank', 'noopener = 1');
  window.open(u, '_blank', 'NoOpener=YES,noreferrer');
  window.open(u, '_blank', 'noopener=true');
  window.open(u, '_blank', 'width=200 noopener');
  window.open(u, '_blank', 'x=1, noopener');
}

export function integerAndSeparatorSpellings(u: string) {
  window.open(u, '_blank', 'noopener=+1');
  window.open(u, '_blank', 'noopener=01');
  window.open(u, '_blank', 'noopener=1abc');
  window.open(u, '_blank', 'noopener = = 1');
  window.open(u, '_blank', 'noopener=1=');
  const w = window;
  w.open(u, '_blank', 'noopener')?.focus();
}

// `self` bound locally is not the global.
export class Dialog {
  open(a: string, b: string): void {}
  go(): void {
    const self = this;
    self.open('a', 'b');
  }
}

// An `open` destructured from a hook is not window.open.
declare function useModal(): { open(a: string, b: object): void };
export function Confirm() {
  const { open } = useModal();
  open('confirm', { title: 'x' });
}

export function safeChain(u: string) {
  window.open(u, '_blank', 'noopener')?.focus();
}

// `self` bound with `let` or `var` is not the global either.
declare function makeThing(): { open(a: string, b: string): void };
export function withLet() {
  let self = makeThing();
  self.open('a', 'b');
}
export function withVar() {
  var self = makeThing();
  self.open('a', 'b');
}

export function roundTwoSafe(u: string) {
  window.open(u, '_blank',
    'noopener,' +
    'noreferrer');
  window?.open(u, '_blank', 'noopener');
  self.open(u, '_blank', 'noopener')?.focus();
  // a chain from a safe call that ends in another `.open` is not a second call
  window.open(u, '_blank', 'noopener')?.document.open();
}

// Not window.open: a name that only starts with `open`, and a one-argument `open`.
declare function openModal(u: string, o: object): void;
openModal(url, {});
open(url);
