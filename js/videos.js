// Video library: data/videos.json is kept up to date by the "Sync YouTube uploads" GitHub Action.
(() => {
  const PAGE = 6, SHORTS_MAX = 15, NEW_DAYS = 7;
  const grid = document.getElementById("vgrid"), more = document.getElementById("more");
  const srow = document.getElementById("srow"), shortsSec = document.getElementById("shorts");
  const fallback = document.getElementById("videos-fallback");
  const rtf = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

  // Only accept real YouTube video ids and thumbnails, whatever ends up in videos.json.
  const okId = id => typeof id === "string" && /^[\w-]{11}$/.test(id);
  const okThumb = u => typeof u === "string" && /^https:\/\/(i\d?\.ytimg\.com|img\.youtube\.com)\//.test(u);

  // Try the stored thumbnail, then YouTube's other sizes, then keep the gradient.
  function setThumb(img, v) {
    const base = "https://i.ytimg.com/vi/" + v.id + "/";
    const list = [v.thumbnail, base + "maxresdefault.jpg", base + "sddefault.jpg", base + "hqdefault.jpg", base + "mqdefault.jpg"]
      .filter((u, i, a) => okThumb(u) && a.indexOf(u) === i);
    let i = 0;
    const next = () => { if (i < list.length) img.src = list[i++]; else img.remove(); };
    img.onerror = next;
    img.onload = () => { if (img.naturalWidth <= 120) next(); }; // YouTube's grey "no image" placeholder
    next();
  }
  document.querySelectorAll("img[data-vid]").forEach(img => setThumb(img, { id: img.dataset.vid, thumbnail: img.src }));

  const clean = t => String(t || "").replace(/#[\p{L}\p{N}_]+/gu, "").replace(/\s{2,}/g, " ").replace(/\s+([!?.,…])/g, "$1").trim() || "Untitled";
  const dur = s => {
    if (!s) return "";
    const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = String(s % 60).padStart(2, "0");
    return h ? h + ":" + String(m).padStart(2, "0") + ":" + x : m + ":" + x;
  };
  const ago = iso => {
    const sec = (new Date(iso) - Date.now()) / 1000;
    for (const [u, n] of [["year", 31536000], ["month", 2592000], ["week", 604800], ["day", 86400], ["hour", 3600], ["minute", 60]])
      if (Math.abs(sec) >= n) return rtf.format(Math.round(sec / n), u);
    return "just now";
  };

  function card(v) {
    const short = v.type === "short";
    const a = document.createElement("a");
    a.className = "vcard";
    a.href = short ? "https://www.youtube.com/shorts/" + v.id : "https://www.youtube.com/watch?v=" + v.id;
    a.target = "_blank"; a.rel = "noopener";
    const th = document.createElement("div"); th.className = "vthumb";
    const img = document.createElement("img");
    img.alt = ""; img.loading = "lazy"; img.decoding = "async";
    img.width = short ? 180 : 480; img.height = short ? 320 : 270;
    setThumb(img, v); th.append(img);
    if (Date.now() - new Date(v.published) < NEW_DAYS * 864e5) {
      const b = document.createElement("span"); b.className = "vbadge"; b.textContent = "NEW"; th.append(b);
    }
    if (v.duration && !short) { const d = document.createElement("span"); d.className = "vdur"; d.textContent = dur(v.duration); th.append(d); }
    const body = document.createElement("div"); body.className = "vbody";
    const t = document.createElement("div"); t.className = "vtitle"; t.textContent = clean(v.title);
    const m = document.createElement("div"); m.className = "vmeta";
    m.textContent = (v.type === "stream" ? "Stream · " : "") + ago(v.published);
    body.append(t, m); a.append(th, body);
    return a;
  }

  async function load(tries = 3) {
    for (let i = 0; i < tries; i++) {
      try {
        const r = await fetch("data/videos.json", { cache: "no-cache" });
        if (!r.ok) throw new Error(r.status);
        const data = await r.json();
        if (!Array.isArray(data.videos)) throw new Error("bad data");
        return data.videos;
      } catch (e) {
        if (i === tries - 1) throw e;
        await new Promise(res => setTimeout(res, 1500 * (i + 1)));
      }
    }
  }

  load().then(all => {
    const seen = new Set();
    const vids = all.filter(v => v && okId(v.id) && !seen.has(v.id) && seen.add(v.id) && v.status !== "upcoming")
      .sort((a, b) => new Date(b.published) - new Date(a.published));
    const long = vids.filter(v => v.type !== "short"), shorts = vids.filter(v => v.type === "short");
    if (long.length) {
      let shown = 0;
      const show = () => {
        long.slice(shown, shown + PAGE).forEach(v => grid.append(card(v)));
        shown = Math.min(shown + PAGE, long.length);
        more.hidden = shown >= long.length;
      };
      show();
      more.onclick = show;
      grid.hidden = false; fallback.hidden = true;
    }
    if (shorts.length) {
      shorts.slice(0, SHORTS_MAX).forEach(v => srow.append(card(v)));
      shortsSec.hidden = false;
    }
  }).catch(e => console.warn("Video library unavailable, showing saved list:", e));
})();
