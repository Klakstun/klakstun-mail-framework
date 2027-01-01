/*
 * Klakstun Mail — backend connection helper
 *
 * Load this file after config.js:
 *   <script src="./config.js"></script>
 *   <script src="./backend-connection.js"></script>
 *
 * Then call:
 *   window.KlakstunMailAPI.checkHealth()
 */

(() => {
  "use strict";

  async function checkHealth(options = {}) {
    const config = window.MAIL_CONFIG;
    const baseUrl = config?.apiBaseUrl?.trim()?.replace(/\/+$/, "");

    if (!baseUrl) {
      throw new Error("API 地址尚未配置。");
    }

    const timeoutMs = Number.isFinite(options.timeoutMs)
      ? Math.max(1000, options.timeoutMs)
      : 8000;

    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => controller.abort(), timeoutMs);

    try {
      const response = await fetch(`${baseUrl}/health`, {
        method: "GET",
        headers: { Accept: "application/json" },
        credentials: "omit",
        cache: "no-store",
        signal: controller.signal
      });

      if (!response.ok) {
        throw new Error(`API 返回 HTTP ${response.status}。`);
      }

      const data = await response.json();

      if (data?.status !== "ok") {
        throw new Error("API 响应格式不符合预期。");
      }

      return {
        ok: true,
        status: data.status,
        service: data.service
      };
    } catch (error) {
      if (error.name === "AbortError") {
        throw new Error("连接 API 超时，请检查服务状态和网络。");
      }

      if (error instanceof TypeError) {
        throw new Error("无法连接 API。请检查 API 地址、CORS 配置和网络。");
      }

      throw error;
    } finally {
      window.clearTimeout(timeoutId);
    }
  }


  async function request(path, { method = "GET", body, token, timeoutMs = 8000 } = {}) {
    const config = window.MAIL_CONFIG;
    const baseUrl = config?.apiBaseUrl?.trim()?.replace(/\/+$/, "");

    if (!baseUrl) {
      throw new Error("API 地址尚未配置。");
    }

    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => controller.abort(), timeoutMs);

    const headers = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (token) headers.Authorization = `Bearer ${token}`;

    try {
      const response = await fetch(`${baseUrl}${path}`, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
        credentials: "omit",
        cache: "no-store",
        signal: controller.signal,
      });

      const data = await response.json().catch(() => null);

      if (!response.ok) {
        const detail = data?.detail;
        const message = Array.isArray(detail)
          ? detail.map((d) => d.msg || String(d)).join("；")
          : detail || `API 返回 HTTP ${response.status}。`;
        throw new Error(message);
      }

      return data;
    } catch (error) {
      if (error.name === "AbortError") {
        throw new Error("连接 API 超时，请检查服务状态和网络。");
      }
      if (error instanceof TypeError) {
        throw new Error("无法连接 API。请检查 API 地址、CORS 配置和网络。");
      }
      throw error;
    } finally {
      window.clearTimeout(timeoutId);
    }
  }

  async function register({ username, password }) {
    const data = await request("/register", {
      method: "POST",
      body: { username, password },
    });
    return { token: data.token, user: data.user };
  }

  async function login({ email, password }) {
    const data = await request("/login", {
      method: "POST",
      body: { email, password },
    });
    return { token: data.token, user: data.user };
  }

  async function me(token) {
    const data = await request("/me", { token });
    return data.user;
  }

  async function logout(token) {
    await request("/logout", { method: "POST", token });
  }

  async function uploadAttachment(token, file) {
    const config = window.MAIL_CONFIG;
    const baseUrl = config?.apiBaseUrl?.trim()?.replace(/\/+$/, "");
    if (!baseUrl) throw new Error("API 地址尚未配置。");

    const form = new FormData();
    form.append("file", file);

    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => controller.abort(), 30000);
    try {
      const response = await fetch(`${baseUrl}/attachments`, {
        method: "POST",
        headers: { Accept: "application/json", Authorization: `Bearer ${token}` },
        body: form,
        credentials: "omit",
        signal: controller.signal,
      });
      const data = await response.json().catch(() => null);
      if (!response.ok) {
        throw new Error(data?.detail || `上传失败（HTTP ${response.status}）。`);
      }
      return data;
    } catch (error) {
      if (error.name === "AbortError") throw new Error("上传超时。");
      if (error instanceof TypeError) throw new Error("无法连接 API。");
      throw error;
    } finally {
      window.clearTimeout(timeoutId);
    }
  }

  async function downloadAttachment(token, key) {
    const config = window.MAIL_CONFIG;
    const baseUrl = config?.apiBaseUrl?.trim()?.replace(/\/+$/, "");
    if (!baseUrl) throw new Error("API 地址尚未配置。");

    const response = await fetch(`${baseUrl}/attachments/${key}`, {
      headers: { Authorization: `Bearer ${token}` },
      credentials: "omit",
    });
    if (!response.ok) throw new Error(`下载失败（HTTP ${response.status}）。`);
    return response.blob();
  }

  async function mailbox(token) {
    return request("/mailbox", { token });
  }

  async function listMails(token, folder = "inbox") {
    return request(`/mails?folder=${encodeURIComponent(folder)}`, { token });
  }

  async function readMail(token, id) {
    return request(`/mails/${id}`, { token });
  }

  async function markRead(token, id) {
    return request(`/mails/${id}/read`, { method: "POST", token });
  }

  async function deleteMail(token, id) {
    await request(`/mails/${id}`, { method: "DELETE", token });
  }

  async function searchMails(token, q) {
    return request(`/mails/search?q=${encodeURIComponent(q)}`, { token });
  }

  async function saveDraft(token, { to = "", subject = "", text = "" }) {
    return request("/mails/drafts", {
      method: "POST",
      body: { to, subject, text },
      token,
    });
  }

  async function updateDraft(token, id, { to = "", subject = "", text = "" }) {
    return request(`/mails/drafts/${id}`, {
      method: "PUT",
      body: { to, subject, text },
      token,
    });
  }

  async function sendDraft(token, id) {
    return request(`/mails/drafts/${id}/send`, { method: "POST", token });
  }

  async function sendMail(token, { to, subject, text }) {
    const data = await request("/send", {
      method: "POST",
      body: { to, subject, text },
      token,
      timeoutMs: 20000,
    });
    return data;
  }

  async function deleteAttachment(token, key) {
    const config = window.MAIL_CONFIG;
    const baseUrl = config?.apiBaseUrl?.trim()?.replace(/\/+$/, "");
    if (!baseUrl) throw new Error("API 地址尚未配置。");

    const response = await fetch(`${baseUrl}/attachments/${key}`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${token}` },
      credentials: "omit",
    });
    if (!response.ok) throw new Error(`删除失败（HTTP ${response.status}）。`);
  }

  window.KlakstunMailAPI = Object.freeze({
    checkHealth, register, login, me, logout,
    uploadAttachment, downloadAttachment, deleteAttachment, sendMail,
    mailbox, listMails, readMail, markRead, deleteMail,
    searchMails, saveDraft, updateDraft, sendDraft,
  });
})();
