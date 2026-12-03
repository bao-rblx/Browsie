// Backend client. Every failure throws so callers can apply BR-08 (UNKNOWN, never BENIGN).

const TIMEOUTS = { text: 6000, image: 15000, other: 4000 };

async function request(settings, path, { method = "GET", body, timeout = TIMEOUTS.other } = {}) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeout);
  try {
    const res = await fetch(settings.backendUrl.replace(/\/+$/, "") + path, {
      method,
      signal: ctrl.signal,
      headers: {
        "Content-Type": "application/json",
        ...(settings.apiToken ? { "X-Browsie-Token": settings.apiToken } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    });
    if (!res.ok) {
      let msg = `HTTP ${res.status}`;
      try {
        const data = await res.json();
        if (data?.error?.message) msg = data.error.message;
      } catch {
        // non-JSON error body
      }
      const err = new Error(msg);
      err.status = res.status;
      throw err;
    }
    return await res.json();
  } finally {
    clearTimeout(timer);
  }
}

const allowlistDomains = (s, extra = []) => {
  const seen = new Set();
  const out = [];
  for (const e of [...(extra || []), ...(s.allowlist || [])]) {
    const d = e.domain || e;
    if (d && !seen.has(d)) {
      seen.add(d);
      out.push(d);
    }
  }
  return out;
};

export const api = {
  health: (s) => request(s, "/health"),
  config: (s) => request(s, "/config"),
  analyzeText: (s, text, url, globalAllowlist = []) =>
    request(s, "/analyze-text", {
      method: "POST", timeout: TIMEOUTS.text,
      body: { text, url, sensitivity: s.sensitivity, allowlist: allowlistDomains(s, globalAllowlist), lang: s.lang },
    }),
  analyzeImage: (s, { imageBase64, mimeType, ocrText }, url, globalAllowlist = []) =>
    request(s, "/analyze-image", {
      method: "POST", timeout: TIMEOUTS.image,
      body: { imageBase64, mimeType, ocrText, url, sensitivity: s.sensitivity, allowlist: allowlistDomains(s, globalAllowlist), lang: s.lang },
    }),
  reportFeedback: (s, { detectionId, suggestedLabel, note = "" }) =>
    request(s, "/feedback", {
      method: "POST",
      timeout: TIMEOUTS.other,
      body: { detectionId, suggestedLabel, note },
    }),
};
