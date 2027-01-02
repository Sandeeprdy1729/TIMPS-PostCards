const crypto = require("crypto");
const { put, del } = require("@vercel/blob");

const SUBS_PREFIX = "subs/";
const ALLOWED_ORIGIN = (process.env.ALLOWED_ORIGIN || "https://sandeeprdy1729.github.io").replace(/\/$/, "");

function idFor(endpoint) {
  return crypto.createHash("sha256").update(endpoint).digest("hex").slice(0, 32);
}

function parseBody(body) {
  if (!body) return null;
  if (typeof body === "string") {
    try {
      return JSON.parse(body);
    } catch {
      return null;
    }
  }
  return body;
}

function setCors(req, res) {
  const origin = req.headers.origin || "";
  // Allow only the configured production origin (and same-origin/non-browser requests).
  if (origin && origin === ALLOWED_ORIGIN) {
    res.setHeader("Access-Control-Allow-Origin", origin);
    res.setHeader("Vary", "Origin");
  } else if (!origin) {
    // Non-browser/server calls (no Origin header) are not CORS-restricted.
    res.setHeader("Access-Control-Allow-Origin", ALLOWED_ORIGIN);
  }
  res.setHeader("Access-Control-Allow-Methods", "POST, DELETE, OPTIONS");
  res.setHeader("Access-Control-Allow-Headers", "Content-Type");
}

module.exports = async function handler(req, res) {
  setCors(req, res);
  const origin = req.headers.origin || "";
  if (origin && origin !== ALLOWED_ORIGIN) {
    return res.status(403).json({ error: "origin not allowed" });
  }
  if (req.method === "OPTIONS") return res.status(204).end();

  const subscription = parseBody(req.body);

  try {
    if (req.method === "POST") {
      if (!subscription || !subscription.endpoint) {
        return res.status(400).json({ error: "missing endpoint" });
      }
      const pathname = SUBS_PREFIX + idFor(subscription.endpoint) + ".json";
      await put(pathname, JSON.stringify(subscription), {
        access: "private",
        addRandomSuffix: false,
        allowOverwrite: true,
        contentType: "application/json",
      });
      return res.status(200).json({ ok: true });
    }

    if (req.method === "DELETE") {
      if (!subscription || !subscription.endpoint) {
        return res.status(400).json({ error: "missing endpoint" });
      }
      await del(SUBS_PREFIX + idFor(subscription.endpoint) + ".json");
      return res.status(200).json({ ok: true });
    }

    return res.status(405).json({ error: "method not allowed" });
  } catch (err) {
    return res.status(500).json({ error: err.message });
  }
};