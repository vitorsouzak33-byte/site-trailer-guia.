const https = require("https");
function fetchText(url) {
  return new Promise((resolve, reject) => {
    https.get(url, { headers: { "User-Agent": "Mozilla/5.0" }, timeout: 9500 }, (res) => {
      if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location) return resolve(fetchText(res.headers.location));
      let data = "";
      res.on("data", (chunk) => (data += chunk));
      res.on("end", () => resolve(data));
    }).on("error", reject);
  });
}
function cleanName(name) {
  return String(name || "").toUpperCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "")
    .replace(/\[.*?\]|\(.*?\)/g, " ").replace(/&/g, " E ")
    .replace(/\b(FHD|FULL\s*HD|HD|SD|4K|UHD|8K|H\.?265|H\.?264|HEVC|60FPS|ALT|BKP|BACKUP|24H|BR|BRA|BRAZIL|TV|CANAL|REDE)\b/g, " ")
    .replace(/\b[1-9]\b$/g, " ").replace(/[^A-Z0-9 ]/g, " ").replace(/\s+/g, " ").trim();
}
let cacheData = null, cacheTime = 0;
exports.handler = async function (event) {
  const headers = { "Access-Control-Allow-Origin": "*", "Content-Type": "application/json; charset=utf-8" };
  try {
    const now = Date.now();
    if (!cacheData || now - cacheTime > 15 * 60 * 1000) {
      const urls = [
        Buffer.from("aHR0cHM6Ly9lcGcucHcveG1sdHYvZXBnX0JSLnhtbA==","base64").toString(),
        Buffer.from("aHR0cHM6Ly93d3cub3Blbi1lcGcuY29tL2ZpbGVzL2JyYXppbDEueG1s","base64").toString(),
        Buffer.from("aHR0cHM6Ly93d3cub3Blbi1lcGcuY29tL2ZpbGVzL2JyYXppbDIueG1s","base64").toString()
      ];
      const channels = {};
      const parseT = (s) => Date.UTC(+s.slice(0,4), +s.slice(4,6)-1, +s.slice(6,8), +s.slice(8,10)+3, +s.slice(10,12), +s.slice(12,14));
      for (const u of urls) {
        try {
          const xml = await fetchText(u);
          if (!xml || !xml.includes("<programme")) continue;
          const chRe = /<channel id="([^"]+)"[^>]*>[\s\S]*?<display-name[^>]*>([^<]+)<\/display-name>(?:[\s\S]*?<icon src="([^"]+)")?/gi;
          let m;
          while ((m = chRe.exec(xml)) !== null) {
            const raw = m[2].trim(), cl = cleanName(raw), key = u + "::" + m[1];
            channels[key] = { id: m[1], name: raw, clean: cl, compact: cl.replace(/\s+/g, ""), icon: m[3] || "", programs: [] };
          }
          const prRe = /<programme start="(\d{14})[^"]*" stop="(\d{14})[^"]*" channel="([^"]+)"[^>]*>[\s\S]*?<title[^>]*>([^<]+)<\/title>(?:[\s\S]*?<desc[^>]*>([^<]*))?/gi;
          while ((m = prRe.exec(xml)) !== null) {
            const ch = channels[u + "::" + m[3]]; if (!ch) continue;
            const start = parseT(m[1]), stop = parseT(m[2]);
            if (stop >= now - 3600000 && start <= now + 18 * 3600000) {
              ch.programs.push({ start, stop, title: m[4].replace(/&amp;/g, "&").replace(/&quot;/g, '"').trim(), desc: (m[5] || "").replace(/&amp;/g, "&").replace(/&quot;/g, '"').trim() });
            }
          }
        } catch (e) {}
      }
      const byCompact = {};
      Object.values(channels).forEach((c) => {
        if (c.programs.length > 0 && c.compact && (!byCompact[c.compact] || c.programs.length > byCompact[c.compact].programs.length)) {
          byCompact[c.compact] = c;
        }
      });
      cacheData = Object.values(byCompact);
      cacheTime = now;
    }
    const q = cleanName((event.queryStringParameters && event.queryStringParameters.canal) || "");
    const qCompact = q.replace(/\s+/g, "");
    if (qCompact) {
      const match = cacheData.find((c) => c.compact === qCompact) ||
                    cacheData.find((c) => c.compact.includes(qCompact) || qCompact.includes(c.compact));
      return { statusCode: 200, headers, body: JSON.stringify({ ok: true, channel: match || null }) };
    }
    const summary = cacheData.slice(0, 260).map((c) => ({ id: c.id, name: c.name, clean: c.clean, icon: c.icon, programs: c.programs.slice(0, 8) }));
    return { statusCode: 200, headers, body: JSON.stringify({ ok: true, total: summary.length, channels: summary }) };
  } catch (err) {
    return { statusCode: 200, headers, body: JSON.stringify({ ok: false, error: err.message, channels: [] }) };
  }
};