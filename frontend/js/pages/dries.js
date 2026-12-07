/* 皮革鞣制台 · 干燥定型
 * LT05：干燥预审灯读同一铬态合同——低铬且无正式渗透边时预审不点亮。 */
(function () {
  const api = "/api/dries";
  const title = "干燥定型";

  async function refreshPrecheck() {
    const data = await LT.get("/api/dries/dry-precheck");
    LTCR.renderDryPrecheck(document.getElementById("cr-dry-precheck"), data);
  }

  async function refresh() {
    const rows = await LT.get(api);
    LT.renderTable(document.getElementById("data-table"), rows.items || [],
      ["id", "dry_no", "drum_no", "moisture_pct", "status", "note"]);
    const sum = await LT.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
    await refreshPrecheck();
  }

  function bind() {
    LT.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => LT.flash(e, true));
    const dryBtn = document.getElementById("btn-cr-dry-refresh");
    if (dryBtn) dryBtn.onclick = () => refreshPrecheck().catch((e) => LT.flash(e, true));
    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        body.moisture_pct = Number(body.moisture_pct);
        await LT.post(api, body);
        LT.flash(title + "已写入（预审灯已重算）", false);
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
