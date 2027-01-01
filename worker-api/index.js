/**
 * Klakstun Mail API — Cloudflare Workers version.
 *
 * Replaces the FastAPI backend for the edge. Everything lives in D1
 * (users, sessions, mails) and R2 (attachments). No Python involved.
 *
 * Bindings (wrangler.toml):
 *   DB           D1 database
 *   BUCKET       R2 bucket
 *   EMAIL_DOMAIN / CORS_ORIGINS / R2_PREFIX / MAIL_FROM …
 *   RESEND_API_KEY (secret)
 */

const json = (data, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8" },
  });

const err = (status, detail) => json({ detail }, status);

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const path = url.pathname;
    const method = request.method;

    // CORS preflight
    if (method === "OPTIONS") {
      return new Response(null, { status: 204, headers: corsHeaders(env, request) });
    }

    try {
      const res = await route(request, env, path, method, url);
      return withCors(res, env, request);
    } catch (e) {
      console.error(e);
      return withCors(err(500, "服务器内部错误。"), env, request);
    }
  },
};

function corsHeaders(env, request) {
  const origin = request.headers.get("Origin") || "";
  const allowed = (env.CORS_ORIGINS || "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  const ok = allowed.includes(origin) || allowed.includes("*");
  return {
    "Access-Control-Allow-Origin": ok ? origin : allowed[0] || "",
    "Access-Control-Allow-Methods": "GET,POST,PUT,DELETE,OPTIONS",
    "Access-Control-Allow-Headers": "Accept,Content-Type,Authorization",
    "Access-Control-Max-Age": "86400",
    Vary: "Origin",
  };
}

function withCors(res, env, request) {
  const headers = new Headers(res.headers);
  for (const [k, v] of Object.entries(corsHeaders(env, request))) headers.set(k, v);
  return new Response(res.body, { status: res.status, headers });
}

async function route(request, env, path, method, url) {
  // ---- health ----
  if (method === "GET" && path === "/health")
    return json({ status: "ok", service: "Klakstun Mail API" });

  // ---- auth ----
  if (method === "POST" && path === "/register") return register(request, env);
  if (method === "POST" && path === "/login") return login(request, env);
  if (method === "GET" && path === "/me") return me(request, env);
  if (method === "POST" && path === "/logout") return logout(request, env);

  // ---- inbound (Cloudflare Email Worker) ----
  if (method === "POST" && path === "/inbound") return inbound(request, env);

  // ---- mailbox ----
  if (method === "GET" && path === "/mailbox") return mailbox(request, env);
  if (method === "GET" && path === "/mails") return listMails(request, env);
  if (method === "GET" && path === "/mails/search") return searchMails(request, env);
  if (method === "POST" && path === "/mails/drafts") return saveDraft(request, env);
  {
    const m = path.match(/^\/mails\/drafts\/(\d+)$/);
    if (method === "PUT" && m) return updateDraft(request, env, Number(m[1]));
  }
  {
    const m = path.match(/^\/mails\/drafts\/(\d+)\/send$/);
    if (method === "POST" && m) return sendDraft(request, env, Number(m[1]));
  }
  {
    const m = path.match(/^\/mails\/(\d+)$/);
    if (method === "GET" && m) return readMail(request, env, Number(m[1]));
    if (method === "DELETE" && m) return deleteMail(request, env, Number(m[1]));
  }
  {
    const m = path.match(/^\/mails\/(\d+)\/read$/);
    if (method === "POST" && m) return markRead(request, env, Number(m[1]));
  }

  // ---- send ----
  if (method === "POST" && path === "/send") return sendMail(request, env);

  // ---- attachments ----
  if (method === "POST" && path === "/attachments") return uploadAttachment(request, env);
  {
    const m = path.match(/^\/attachments\/(.+)$/);
    if (m) {
      const key = decodeURIComponent(m[1]);
      if (method === "GET") return getAttachment(request, env, key);
      if (method === "DELETE") return deleteAttachment(request, env, key);
    }
  }

  return err(404, "Not found");
}

/* ------------------------------------------------------------ helpers */

const nowIso = () => new Date().toISOString();

function bearer(request) {
  const h = request.headers.get("Authorization") || "";
  return h.toLowerCase().startsWith("bearer ") ? h.slice(7).trim() : "";
}

async function getBody(request) {
  try {
    return await request.json();
  } catch {
    return {};
  }
}

async function hashPassword(password) {
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(password),
    "PBKDF2",
    false,
    ["deriveBits"]
  );
  const bits = await crypto.subtle.deriveBits(
    { name: "PBKDF2", hash: "SHA-256", salt, iterations: 100000 },
    key,
    256
  );
  const hex = (a) => [...new Uint8Array(a)].map((b) => b.toString(16).padStart(2, "0")).join("");
  return `pbkdf2$${hex(salt)}$${hex(bits)}`;
}

async function verifyPassword(password, stored) {
  const parts = String(stored || "").split("$");
  if (parts.length !== 3 || parts[0] !== "pbkdf2") return false;
  const salt = hexToBytes(parts[1]);
  const expected = parts[2];
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(password),
    "PBKDF2",
    false,
    ["deriveBits"]
  );
  const bits = await crypto.subtle.deriveBits(
    { name: "PBKDF2", hash: "SHA-256", salt, iterations: 100000 },
    key,
    256
  );
  const hex = [...new Uint8Array(bits)].map((b) => b.toString(16).padStart(2, "0")).join("");
  return constantTimeEqual(hex, expected);
}

function hexToBytes(hex) {
  const out = new Uint8Array(hex.length / 2);
  for (let i = 0; i < out.length; i++) out[i] = parseInt(hex.substr(i * 2, 2), 16);
  return out;
}

function constantTimeEqual(a, b) {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

function newToken() {
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  return btoa(String.fromCharCode(...bytes))
    .replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function validUsername(u) {
  if (!(u.length >= 3 && u.length <= 32)) return false;
  if (!/^[a-z0-9].*[a-z0-9]$/.test(u)) return false;
  return /^[a-z0-9._-]+$/.test(u);
}

const publicUser = (row) => ({
  id: row.id, username: row.username, email: row.email, created_at: row.created_at,
});

async function requireUser(request, env) {
  const token = bearer(request);
  if (!token) return { error: err(401, "未登录。") };
  const row = await env.DB.prepare(
    "SELECT u.* FROM users u JOIN sessions s ON s.user_id = u.id WHERE s.token = ?"
  ).bind(token).first();
  if (!row) return { error: err(401, "登录已失效，请重新登录。") };
  return { user: row, token };
}

/* ------------------------------------------------------------ auth */

async function register(request, env) {
  const { username: rawName, password } = await getBody(request);
  const username = String(rawName || "").trim().toLowerCase();

  if (!validUsername(username))
    return err(422, "用户名格式不正确：需为 3–32 位，小写字母、数字及 . _ -。");
  if (!password || password.length < 12)
    return err(422, "密码至少需要 12 个字符。");

  const email = `${username}@${env.EMAIL_DOMAIN}`;
  const exists = await env.DB.prepare(
    "SELECT 1 FROM users WHERE username = ? OR email = ?"
  ).bind(username, email).first();
  if (exists) return err(409, "该用户名已被占用。");

  const hash = await hashPassword(password);
  const created = nowIso();
  const result = await env.DB.prepare(
    "INSERT INTO users (username, email, password_hash, created_at) VALUES (?, ?, ?, ?)"
  ).bind(username, email, hash, created).run();

  const user = { id: result.meta.last_row_id, username, email, created_at: created };
  const token = newToken();
  await env.DB.prepare(
    "INSERT INTO sessions (token, user_id, created_at) VALUES (?, ?, ?)"
  ).bind(token, user.id, created).run();

  return json({ token, user }, 201);
}

async function login(request, env) {
  const { email: rawEmail, password } = await getBody(request);
  const email = String(rawEmail || "").trim().toLowerCase();

  const row = await env.DB.prepare(
    "SELECT * FROM users WHERE email = ?"
  ).bind(email).first();

  if (!row || !(await verifyPassword(password, row.password_hash)))
    return err(401, "邮箱或密码不正确。");

  const token = newToken();
  await env.DB.prepare(
    "INSERT INTO sessions (token, user_id, created_at) VALUES (?, ?, ?)"
  ).bind(token, row.id, nowIso()).run();

  return json({ token, user: publicUser(row) });
}

async function me(request, env) {
  const { user, error } = await requireUser(request, env);
  if (error) return error;
  return json({ user: publicUser(user) });
}

async function logout(request, env) {
  const token = bearer(request);
  if (token) await env.DB.prepare("DELETE FROM sessions WHERE token = ?").bind(token).run();
  return new Response(null, { status: 204 });
}

/* ------------------------------------------------------------ inbound */

const DEFAULT_EMAIL_DOMAIN = "klakstun.xyz";

async function inbound(request, env) {
  const supplied = request.headers.get("x-inbound-secret") || "";
  const secret = env.INBOUND_SECRET || "";
  if (!secret || supplied !== secret) return err(401, "收件校验失败。");

  const payload = await getBody(request);
  const email = String(payload.to || "").trim().toLowerCase();
  const user = await env.DB.prepare("SELECT * FROM users WHERE email = ?").bind(email).first();
  if (!user) return json({ status: "ignored" }, 201);

  await env.DB.prepare(
    "INSERT INTO mails (user_id, folder, sender, recipients, subject, body, body_html, is_read, received_at) " +
    "VALUES (?, 'inbox', ?, ?, ?, ?, ?, 0, ?)"
  ).bind(
    user.id,
    payload.from || "",
    email,
    payload.subject || "",
    payload.text || "",
    payload.html || "",
    payload.received_at || nowIso()
  ).run();

  return json({ status: "ok" }, 201);
}

/* ------------------------------------------------------------ mailbox */

function summary(m) {
  return {
    id: m.id, folder: m.folder, sender: m.sender, recipients: m.recipients,
    subject: m.subject, is_read: !!m.is_read, received_at: m.received_at,
  };
}

async function mailbox(request, env) {
  const { user, error } = await requireUser(request, env);
  if (error) return error;

  const rows = await env.DB.prepare(
    "SELECT folder, COUNT(*) AS n FROM mails WHERE user_id = ? GROUP BY folder"
  ).bind(user.id).all();
  const counts = { inbox: 0, sent: 0, drafts: 0, spam: 0, trash: 0 };
  for (const r of rows.results || []) counts[r.folder] = r.n;

  const unread = await env.DB.prepare(
    "SELECT COUNT(*) AS n FROM mails WHERE user_id = ? AND folder = 'inbox' AND is_read = 0"
  ).bind(user.id).first();

  return json({ folders: counts, unread: unread ? unread.n : 0 });
}

async function listMails(request, env) {
  const { user, error } = await requireUser(request, env);
  if (error) return error;

  const folder = new URL(request.url).searchParams.get("folder") || "inbox";
  const limit = Number(new URL(request.url).searchParams.get("limit") || 50);
  if (!["inbox", "sent", "drafts", "spam", "trash"].includes(folder))
    return err(422, "未知的文件夹。");

  const rows = await env.DB.prepare(
    "SELECT * FROM mails WHERE user_id = ? AND folder = ? ORDER BY received_at DESC, id DESC LIMIT ?"
  ).bind(user.id, folder, Math.min(Math.max(limit, 1), 200)).all();

  return json({ folder, mails: (rows.results || []).map(summary) });
}

async function searchMails(request, env) {
  const { user, error } = await requireUser(request, env);
  if (error) return error;

  const q = (new URL(request.url).searchParams.get("q") || "").trim().toLowerCase();
  if (!q) return json({ query: "", mails: [] });

  const like = `%${q}%`;
  const rows = await env.DB.prepare(
    "SELECT * FROM mails WHERE user_id = ? AND (" +
    "lower(subject) LIKE ? OR lower(sender) LIKE ? OR lower(recipients) LIKE ? OR lower(body) LIKE ?) " +
    "ORDER BY received_at DESC, id DESC LIMIT 200"
  ).bind(user.id, like, like, like, like).all();

  return json({ query: q, mails: (rows.results || []).map(summary) });
}

async function readMail(request, env, id) {
  const { user, error } = await requireUser(request, env);
  if (error) return error;
  const row = await env.DB.prepare(
    "SELECT * FROM mails WHERE id = ? AND user_id = ?"
  ).bind(id, user.id).first();
  if (!row) return err(404, "邮件不存在。");
  return json({ mail: { ...row, is_read: !!row.is_read } });
}

async function markRead(request, env, id) {
  const { user, error } = await requireUser(request, env);
  if (error) return error;
  const r = await env.DB.prepare(
    "UPDATE mails SET is_read = 1 WHERE id = ? AND user_id = ?"
  ).bind(id, user.id).run();
  if (!r.meta.changes) return err(404, "邮件不存在。");
  return json({ status: "ok" });
}

async function deleteMail(request, env, id) {
  const { user, error } = await requireUser(request, env);
  if (error) return error;
  const r = await env.DB.prepare(
    "DELETE FROM mails WHERE id = ? AND user_id = ?"
  ).bind(id, user.id).run();
  if (!r.meta.changes) return err(404, "邮件不存在。");
  return new Response(null, { status: 204 });
}

/* ------------------------------------------------------------ drafts */

async function saveDraft(request, env) {
  const { user, error } = await requireUser(request, env);
  if (error) return error;

  const { to = "", subject = "", text = "" } = await getBody(request);
  const r = await env.DB.prepare(
    "INSERT INTO mails (user_id, folder, recipients, subject, body, received_at) " +
    "VALUES (?, 'drafts', ?, ?, ?, ?)"
  ).bind(user.id, String(to).trim(), String(subject).trim(), text, nowIso()).run();

  const row = await env.DB.prepare("SELECT * FROM mails WHERE id = ?")
    .bind(r.meta.last_row_id).first();
  return json({ mail: { ...row, is_read: !!row.is_read } }, 201);
}

async function updateDraft(request, env, id) {
  const { user, error } = await requireUser(request, env);
  if (error) return error;

  const existing = await env.DB.prepare(
    "SELECT * FROM mails WHERE id = ? AND user_id = ?"
  ).bind(id, user.id).first();
  if (!existing || existing.folder !== "drafts") return err(404, "草稿不存在。");

  const { to = "", subject = "", text = "" } = await getBody(request);
  await env.DB.prepare(
    "UPDATE mails SET recipients = ?, subject = ?, body = ? WHERE id = ? AND user_id = ?"
  ).bind(String(to).trim(), String(subject).trim(), text, id, user.id).run();

  const row = await env.DB.prepare("SELECT * FROM mails WHERE id = ?").bind(id).first();
  return json({ mail: { ...row, is_read: !!row.is_read } });
}

async function sendDraft(request, env, id) {
  const { user, error } = await requireUser(request, env);
  if (error) return error;

  const draft = await env.DB.prepare(
    "SELECT * FROM mails WHERE id = ? AND user_id = ?"
  ).bind(id, user.id).first();
  if (!draft || draft.folder !== "drafts") return err(404, "草稿不存在。");

  if (!draft.recipients || !draft.subject.trim() || !draft.body.trim())
    return err(422, "收件人、主题、正文都要填。");

  const sent = await sendViaProvider(env, draft.recipients, draft.subject, draft.body);
  if (sent.error) return err(502, sent.error);

  await env.DB.prepare(
    "UPDATE mails SET folder = 'sent', is_read = 1 WHERE id = ? AND user_id = ?"
  ).bind(id, user.id).run();

  return json({ id: sent.id, subject: draft.subject });
}

/* ------------------------------------------------------------ send */

async function sendMail(request, env) {
  const { user, error } = await requireUser(request, env);
  if (error) return error;

  const { to = "", subject = "", text = "" } = await getBody(request);
  const recipient = String(to).trim();
  const subj = String(subject).trim();

  if (!recipient || !recipient.includes("@")) return err(422, "收件人邮箱格式不正确。");
  if (!subj) return err(422, "主题不能为空。");
  if (!text.trim()) return err(422, "正文不能为空。");

  const sent = await sendViaProvider(env, recipient, subj, text);
  if (sent.error) return err(502, sent.error);

  await env.DB.prepare(
    "INSERT INTO mails (user_id, folder, sender, recipients, subject, body, is_read, received_at) " +
    "VALUES (?, 'sent', 'me', ?, ?, ?, 1, ?)"
  ).bind(user.id, recipient, subj, text, nowIso()).run();

  return json({ id: sent.id, to: recipient, subject: subj }, 201);
}

async function sendViaProvider(env, to, subject, text) {
  if (!env.RESEND_API_KEY || !env.MAIL_FROM) {
    return { error: "发信未配置：缺少 RESEND_API_KEY 或 MAIL_FROM。" };
  }
  const api = (env.MAIL_API_BASE || "https://api.resend.com").replace(/\/$/, "");
  const res = await fetch(`${api}/emails`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.RESEND_API_KEY}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ from: env.MAIL_FROM, to: [to], subject, text }),
  });
  if (!res.ok) {
    const d = await res.json().catch(() => ({}));
    return { error: `发信失败（HTTP ${res.status}）${d.message || ""}` };
  }
  const data = await res.json();
  return { id: data.id || "" };
}

/* ------------------------------------------------------------ attachments */

async function uploadAttachment(request, env) {
  const { user, error } = await requireUser(request, env);
  if (error) return error;

  const form = await request.formData();
  const file = form.get("file");
  if (!file || typeof file === "string") return err(422, "没有文件。");

  const data = new Uint8Array(await file.arrayBuffer());
  if (data.length === 0) return err(422, "文件是空的。");

  const prefix = env.R2_PREFIX || "do-no-delete";
  const key = `attachments/${user.id}/${crypto.randomUUID()}${extOf(file.name)}`;
  await env.BUCKET.put(`${prefix}/${key}`, data, {
    httpMetadata: { contentType: file.type || "application/octet-stream" },
  });

  return json({ key, size: data.length, content_type: file.type || "application/octet-stream" }, 201);
}

function extOf(name) {
  const m = /\.(\w{1,10})$/.exec(name || "");
  return m ? "." + m[1].toLowerCase() : "";
}

async function getAttachment(request, env, key) {
  const { user, error } = await requireUser(request, env);
  if (error) return error;
  if (!key.startsWith(`attachments/${user.id}/`)) return err(404, "附件不存在。");

  const full = `${env.R2_PREFIX || "do-no-delete"}/${key}`;
  const obj = await env.BUCKET.get(full);
  if (!obj) return err(404, "附件不存在。");
  return new Response(obj.body, {
    headers: { "content-type": (obj.httpMetadata && obj.httpMetadata.contentType) || "application/octet-stream" },
  });
}

async function deleteAttachment(request, env, key) {
  const { user, error } = await requireUser(request, env);
  if (error) return error;
  if (!key.startsWith(`attachments/${user.id}/`)) return err(404, "附件不存在。");

  await env.BUCKET.delete(`${env.R2_PREFIX || "do-no-delete"}/${key}`);
  return new Response(null, { status: 204 });
}
