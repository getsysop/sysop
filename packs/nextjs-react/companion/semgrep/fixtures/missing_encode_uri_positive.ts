const seriesId = "GDP";

// ruleid: missing-encode-uri
fetch(`/api/series/${seriesId}/data`);

// ruleid: missing-encode-uri
const slug = "some-slug";
fetch(`/api/embed/${slug}`);

declare const opts: RequestInit;

// ruleid: missing-encode-uri — with an options argument
fetch(`/api/series/${seriesId}/data`, { redirect: "error" });

// ruleid: missing-encode-uri — with options passed by name
fetch(`/api/series/${seriesId}/data`, opts);

// ruleid: missing-encode-uri — window receiver
window.fetch(`/api/series/${seriesId}`);

// ruleid: missing-encode-uri — globalThis receiver, with options
globalThis.fetch(`/api/series/${seriesId}`, opts);

// ruleid: missing-encode-uri — self receiver
self.fetch(`/api/series/${seriesId}`);

// ruleid: missing-encode-uri — one value encoded, the other not
fetch(`/api/series/${encodeURIComponent(seriesId)}/embed/${slug}`);

declare const BACKEND_URL: string;

// ruleid: missing-encode-uri — a base URL opens the template; the later value is still judged
fetch(`${BACKEND_URL}/api/series/${seriesId}`, opts);

declare const path: string;

// ruleid: missing-encode-uri — a value that opens the template, not named as a base URL
fetch(`${seriesId}/items`, opts);

// ruleid: missing-encode-uri — the same, one argument
fetch(`${path}?q=1`);

// ruleid: missing-encode-uri — optional chaining on the receiver
window?.fetch(`/api/series/${seriesId}`);
