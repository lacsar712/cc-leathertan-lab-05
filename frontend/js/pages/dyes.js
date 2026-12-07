/* 皮革鞣制台 · 染色加脂
 * LT05：染色等候队列配色灯读 cr_gate 同一合同——低铬鼓不进可配色皮集合，
 * 假绿（只拧阈值表）无法在此救齐。 */
(function () {
  const api = "/api/dyes";
  const title = "染色加脂";

  async function refreshTint() {
    const q = await LT.get("/api/dyes/tint-queue");
    LTCR.renderTintQueue(document.getElementById("cr-tint-queue"), q);
  }

  async function refresh() {
    const rows = await LT.get(api);
    LT.renderTable(document.getElementById("data-table"), rows.items || [],
      ["id", "dye_no", "drum_no", "fat_pct", "status", "note"]);
    const sum = await LT.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
    await refreshTint();
  }

  function bind() {
    LT.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => LT.flash(e, true));
    const tintBtn = document.getElementById("btn-cr-tint-refresh");
    if (tintBtn) tintBtn.onclick = () => refreshTint().catch((e) => LT.flash(e, true));
    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        body.fat_pct = Number(body.fat_pct);
        await LT.post(api, body);
        LT.flash(title + "已写入（等候队列配色灯已重算）", false);
        e.target.reset();
        await refresh();
      } catch (ex) { LT.flash(ex, true); }
    };
    document.getElementById("btn-cross").onclick = async () => {
      try {
        const ref = document.getElementById("cross-ref").value.trim();
        const out = await LT.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        LT.renderReadiness(document.getElementById("readiness-box"), out.readiness);
      } catch (ex) { LT.flash(ex, true); }
    };
  }

  function start() {
    bind();
    setTimeout(async () => {
      try { await LT.boot(title); await refresh(); }
      catch (e) { LT.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
