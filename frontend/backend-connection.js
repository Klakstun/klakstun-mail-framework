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

  window.KlakstunMailAPI = Object.freeze({ checkHealth });
})();
