// Live panel: shows the stream + chat whenever the channel is live on YouTube.
(() => {
  const API_KEY = YT_API_KEY; // set in js/config.js
  const UPLOADS = "UUKWfQYrCW14ByakqMyXJupg"; // the channel's uploads playlist (live streams appear here)
  const OFFLINE_EVERY = 2 * 60 * 1000, LIVE_EVERY = 3 * 60 * 1000;
  const $ = id => document.getElementById(id);
  const sec = $("live"), nav = $("live-nav"), player = $("live-player"), chat = $("live-chat");
  const panel = $("live-panel"), chatBtn = $("live-chat-btn");
  const desktop = matchMedia("(min-width:860px)");
  let current = null, timer = null, chatOpen = null, failures = 0;

  const api = async (path, params) => {
    const url = "https://www.googleapis.com/youtube/v3/" + path + "?" + new URLSearchParams({ ...params, key: API_KEY });
    const r = await fetch(url, { cache: "no-store" });
    if (!r.ok) throw new Error("YouTube API " + r.status);
    return r.json();
  };

  async function findLive() {
    const list = await api("playlistItems", { part: "contentDetails", playlistId: UPLOADS, maxResults: 15 });
    const ids = (list.items || []).map(i => i.contentDetails.videoId);
    if (!ids.length) return null;
    const vids = await api("videos", { part: "snippet,liveStreamingDetails", id: ids.join(",") });
    return (vids.items || []).find(v => v.snippet.liveBroadcastContent === "live") || null;
  }

  function setChat(open) {
    chatOpen = open;
    chat.hidden = !open;
    panel.classList.toggle("chat-on", open);
    chatBtn.textContent = open ? "Hide chat" : "Show chat";
    chatBtn.setAttribute("aria-expanded", String(open));
    if (open && current && !chat.firstChild) {
      const dark = matchMedia("(prefers-color-scheme: dark)").matches ? "&dark_theme=1" : "";
      const f = document.createElement("iframe");
      f.title = "Live chat";
      f.src = "https://www.youtube.com/live_chat?v=" + current + "&embed_domain=" + location.hostname + dark;
      chat.append(f);
    }
  }
  chatBtn.onclick = () => setChat(!chatOpen);

  function showLive(v) {
    const d = v.liveStreamingDetails || {};
    $("live-viewers").textContent = d.concurrentViewers ? Number(d.concurrentViewers).toLocaleString() + " watching" : "";
    $("live-title").textContent = v.snippet.title;
    if (current === v.id) return; // already showing this stream: just refresh title/viewers
    current = v.id;
    player.replaceChildren(); chat.replaceChildren();
    const f = document.createElement("iframe");
    f.title = "Live stream: " + v.snippet.title;
    f.src = "https://www.youtube.com/embed/" + v.id + "?autoplay=1&mute=1&playsinline=1&rel=0";
    f.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen";
    f.allowFullscreen = true;
    player.append(f);
    $("live-yt").href = "https://www.youtube.com/watch?v=" + v.id;
    sec.hidden = false; nav.hidden = false;
    setChat(chatOpen ?? desktop.matches); // chat open by default on desktop, tap to open on phones
  }

  function hideLive() {
    if (!current) return;
    current = null;
    player.replaceChildren(); chat.replaceChildren();
    sec.hidden = true; nav.hidden = true;
  }

  async function check() {
    clearTimeout(timer);
    if (!API_KEY) return;
    try {
      const v = await findLive();
      failures = 0;
      v ? showLive(v) : hideLive();
    } catch (e) {
      failures++; // keep whatever is showing; back off on repeated errors (quota, network)
      console.warn("Live check failed:", e);
    }
    const wait = (current ? LIVE_EVERY : OFFLINE_EVERY) * Math.min(2 ** failures, 8);
    if (!document.hidden) timer = setTimeout(check, wait);
  }
  // Pause checks while the tab is in the background; check right away when it comes back.
  document.addEventListener("visibilitychange", () => { if (document.hidden) clearTimeout(timer); else check(); });
  check();
})();
