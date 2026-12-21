{
  const API_KEY = YT_API_KEY; // set in js/config.js
  const HANDLE = "@MasterAnglod";
  const subs = document.getElementById("subs");
  const asof = document.getElementById("asof");

  async function update() {
    if (!API_KEY || API_KEY.startsWith("PASTE")) return;
    try {
      const url = "https://www.googleapis.com/youtube/v3/channels?part=statistics&forHandle="
        + encodeURIComponent(HANDLE) + "&key=" + encodeURIComponent(API_KEY);
      const res = await fetch(url, { referrerPolicy: "strict-origin-when-cross-origin", cache: "no-store" });
      if (!res.ok) {
        let why = res.status;
        try { why += " " + ((await res.json()).error.errors[0].reason || ""); } catch (_) {}
        throw new Error(why);
      }
      const data = await res.json();
      const stats = data.items && data.items[0] && data.items[0].statistics;
      if (!stats || stats.hiddenSubscriberCount) return;
      subs.textContent = Number(stats.subscriberCount).toLocaleString();
      asof.textContent = "live from YouTube · updated " +
        new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    } catch (e) {
      console.warn("Subscriber count update failed:", e);
      asof.textContent = "live count unavailable right now (" + e.message + ")";
    }
  }

  update();
  setInterval(update, 5 * 60 * 1000); // refresh every 5 minutes
}
