/**
 * Cloudflare Email Worker — forwards incoming mail to the backend.
 *
 * Deploy this on the Email Routing rule for @klakstun.xyz:
 *   Cloudflare dashboard → Email → Email Routing → Routing rules
 *   → edit the rule → "Send to a Worker" → this worker.
 *
 * Worker settings (Settings → Variables):
 *   INBOUND_URL     https://<your-api-host>/inbound
 *   INBOUND_SECRET  same value as the backend's INBOUND_SECRET
 *
 * The body is sent as JSON:
 *   { from, to, subject, text, html, received_at }
 */

export default {
  async email(message, env) {
    const url = env.INBOUND_URL;
    if (!url) {
      console.error("INBOUND_URL is not set");
      return;
    }

    const text = await streamToString(message.raw);

    const payload = {
      from: message.from,
      to: message.to,
      subject: message.headers.get("subject") || "",
      text,
      html: "",
      received_at: new Date().toISOString(),
    };

    const response = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Inbound-Secret": env.INBOUND_SECRET || "",
      },
      body: JSON.stringify(payload),
    });

    if (!response.ok) {
      console.error(`inbound failed: HTTP ${response.status}`);
    }
  },
};

async function streamToString(stream) {
  const reader = stream.getReader();
  const chunks = [];
  let total = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    chunks.push(value);
    total += value.length;
    if (total > 5 * 1024 * 1024) break;
  }
  const all = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    all.set(chunk, offset);
    offset += chunk.length;
  }
  return new TextDecoder().decode(all);
}
