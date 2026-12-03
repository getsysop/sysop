// Positive fixtures — each should be flagged by missing-fetch-redirect.

const url = "/api/example";

// ruleid: missing-fetch-redirect — one-arg fetch (no options object)
fetch(url);

// ruleid: missing-fetch-redirect — options object without redirect
fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
});

// ruleid: missing-fetch-redirect — explicit redirect: 'follow' is not allowed
fetch(url, {
    method: "GET",
    redirect: "follow",
});

declare const opts: RequestInit;

// ruleid: missing-fetch-redirect — options passed by name (the rule cannot see through the binding)
fetch(url, opts);

// ruleid: missing-fetch-redirect — window receiver, no options
window.fetch(url);

// ruleid: missing-fetch-redirect — globalThis receiver, options without redirect
globalThis.fetch(url, { method: "POST" });

// ruleid: missing-fetch-redirect — self receiver, options by name
self.fetch(url, opts);

// ruleid: missing-fetch-redirect — a promise chain is one call, reported once
fetch(url).then((r) => r.json()).then((j) => j);

// ruleid: missing-fetch-redirect — optional chaining on the receiver
window?.fetch(url);
