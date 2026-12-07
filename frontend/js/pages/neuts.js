/* 皮革鞣制台 · 中和复鞣
 * LT05：中和渗透账（正式行低铬标记 + 乙影子/旁路账 + 转正/沉轨/对账），
 * 写口改走 /api/neuts/penetrate 并带 A/B 工程形态。 */
(function () {
  const api = "/api/neuts";
  const title = "中和复鞣";

  async function refreshLedger() {
    const [board, ledger] = await Promise.all([
      LTCR.board(),
      LT.get("/api/neuts/shadows?include_history=1"),
    ]);
    LTCR.renderPenLedger(document.getElementById("cr-pen-ledger"), {
      board,
      shadows: ledger.shadows || [],
      wishes: ledger.wishes || [],
    }, {
      promote: async (id) => {
        const data = await LT.post(`/api/neuts/shadows/${id}/promote`, {});
        LT.flash("影子已越线对账转正：" + ((data.item && data.item.shadow && data.item.shadow.shadow_no) || id), false);
        await refresh();
      },
      sink: async (id) => {
        await LT.post(`/api/neuts/shadows/${id}/sink`, {});
        LT.flash("影子已沉入只读历史新轨", false);
        await refresh();
      },
    });
  }

  async function refresh() {
    const rows = await LT.get(api);
    LT.renderTable(document.getElementById("data-table"), rows.items || [],
      ["id", "neut_no", "drum_no", "retan_pct", "status", "note"]);
    const sum = await LT.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
    await refreshLedger();
  }

  function bind() {
    LT.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => LT.flash(e, true));
    const crBtn = document.getElementById("btn-cr-refresh");
    if (crBtn) crBtn.onclick = () => refreshLedger().catch((e) => LT.flash(e, true));
    const recBtn = document.getElementById("btn-cr-reconcile");
    if (recBtn) recBtn.onclick = async () => {
      try {
        const rep = await LT.get("/api/crpen/reconcile");
        LT.flash(`对账完成：越线影子转正 ${(rep.promoted_shadows || []).length} 条，` +
          `漂移 ${(rep.drift || []).length} 项，可配色皮 ${(rep.counts && rep.counts.colorable) || 0} 张`,
          (rep.drift || []).length > 0);
        await refresh();
      } catch (e) { LT.flash(e, true); }
    };
    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        body.retan_pct = Number(body.retan_pct);
        const data = await LT.post("/api/neuts/penetrate", body);
        const item = data.item || {};
        if (item.outcome === "shadowed") {
          LT.flash(`乙形态：心愿已入旁路账册，影子 ${item.shadow.shadow_no} 凭证 ${item.shadow.voucher}（主中和未改）`, false);
        } else {
          LT.flash(`甲形态：正式渗透已落账 ${item.neutral ? item.neutral.neut_no : body.neut_no}`, false);
        }
        e.target.reset();
        e.target.querySelector('select[name="form"]').value = "A";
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
