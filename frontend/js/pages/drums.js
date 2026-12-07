/* 皮革鞣制台 · 鞣制转鼓
 * LT05：铬指针读点大屏 + 读点详情 + 复鞣策略抽屉，三面同读 LTCR 合同。 */
(function () {
  const api = "/api/drums";
  const title = "鞣制转鼓";
  let crBoard = null;

  function selectDrum(drumNo) {
    if (!crBoard) return;
    const d = (crBoard.drums || []).find((x) => x.drum_no === drumNo);
    LTCR.renderDetail(document.getElementById("cr-detail"), d || null);
  }

  async function refreshCr() {
    crBoard = await LTCR.board();
    LTCR.renderBigscreen(document.getElementById("cr-bigscreen"), crBoard, selectDrum);
    LTCR.renderStrategy(document.getElementById("cr-strategy"), crBoard, refreshCr);
    const first = (crBoard.drums || []).find((d) => d.low) || (crBoard.drums || [])[0];
    if (first) selectDrum(first.drum_no);
    else LTCR.renderDetail(document.getElementById("cr-detail"), null);
  }

  async function refresh() {
    const rows = await LT.get(api);
    LT.renderTable(document.getElementById("data-table"), rows.items || [],
      ["id", "drum_no", "hide_lot", "chrome_pct", "status", "note"]);
    const sum = await LT.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
    await refreshCr();
  }

  function bind() {
    LT.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => LT.flash(e, true));
    const crBtn = document.getElementById("btn-cr-refresh");
    if (crBtn) crBtn.onclick = () => refreshCr().catch((e) => LT.flash(e, true));
    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await LT.post(api, body);
        LT.flash(title + "读点已写入", false);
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
