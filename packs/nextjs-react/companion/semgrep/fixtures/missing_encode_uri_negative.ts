const seriesId = "GDP";

// ok: missing-encode-uri — encoded
fetch(`/api/series/${encodeURIComponent(seriesId)}/data`);

// ok: missing-encode-uri — static template, no interpolation
fetch(`/api/series/GDPC1/data`);

// ok: missing-encode-uri — non-fetch call
const url = `/api/series/${seriesId}/data`;

declare const opts: RequestInit;
declare const client: { fetch(u: string): Promise<Response> };

// ok: missing-encode-uri — encoded, with options
fetch(`/api/series/${encodeURIComponent(seriesId)}/data`, opts);

// ok: missing-encode-uri — window receiver, encoded
window.fetch(`/api/series/${encodeURIComponent(seriesId)}`, { redirect: "error" });

// ok: missing-encode-uri — static template with options
fetch(`/api/series/GDPC1/data`, opts);

// ok: missing-encode-uri — a method on some other object is not fetch()
client.fetch(`/api/series/${seriesId}`);

declare const BACKEND_URL: string;

// ok: missing-encode-uri — a base URL opening the template is not a path segment
fetch(`${BACKEND_URL}/api/insights?limit=6`, opts);

// ok: missing-encode-uri — a base URL, then an encoded segment
fetch(`${BACKEND_URL}/api/insights/${encodeURIComponent(seriesId)}`, { redirect: "error" });

// ok: missing-encode-uri — a function whose name only starts with fetch
declare function fetchData(u: string): Promise<unknown>;
fetchData(`/api/series/${seriesId}`);

// ok: missing-encode-uri — a base URL opening a one-argument fetch
fetch(`${BACKEND_URL}/api/insights/slugs`);

declare const API_BASE: string;
declare const config: { apiOrigin: string };

// ok: missing-encode-uri — an opening value named as a base URL
fetch(`${API_BASE}/v1/series`);

// ok: missing-encode-uri — a base URL read off an object
fetch(`${config.apiOrigin}/v1/${encodeURIComponent(seriesId)}`, opts);

declare const API_HOST: string;
declare const apiEndpoint: string;

// ok: missing-encode-uri — an opening value named as a host or an endpoint
fetch(`${API_HOST}/v1/series`);
fetch(`${apiEndpoint}/series`, opts);
