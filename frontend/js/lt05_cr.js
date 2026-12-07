/* LT05 低铬联防 · 三表面同码共享模块
 * 列表（转鼓读点大屏）、详情（读点卡片）、策略（复鞣策略抽屉）、
 * 中和渗透账、染色候补灯、干燥预审全部消费 /api/cr-gate/board 同一合同，
 * 不允许各页自造铬态口径。 */
(function () {
  "use strict";
  const LTCR = {};

  LTCR.esc = function (s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[c]));
  };

  LTCR.lamp = function (lamp, text) {
    const cls = lamp === "green" ? "green" : lamp === "red" ? "red" : "gray";
    const label = text || (lamp === "green" ? "可下料绿" : lamp === "red" ? "低铬拦截红" : "待定");
    return `<span class="lamp ${cls}"><i></i>${LTCR.esc(label)}</span>`;
  };

  LTCR.board = function () { return LT.get("/api/cr-gate/board"); };

  /* ---------- 转鼓读点大屏（列表面） ---------- */
  LTCR.renderBigscreen = function (el, board, onSelect) {
    if (!el) return;
    const drums = board.drums || [];
    if (!drums.length) { el.innerHTML = '<p class="muted">暂无转鼓读点（先在本页“本工序写入”登记 drum_no + chrome_pct）。</p>'; return; }
    el.innerHTML = '<div class="cr-board">' + drums.map((d) => {
      const ratio = d.chrome_pct == null ? 0 : Math.max(0, Math.min(100, (Number(d.chrome_pct) / Math.max(Number(board.threshold) || 1, 0.01)) * 100));
      const ok = d.cr_lamp === "green";
      let pen;
      if (d.formal_pen) {
        pen = `正式渗透 ${LTCR.esc(d.formal_pen.neut_no || d.formal_pen.neut_no)}` +
          (d.formal_pen.voucher ? ` · <span class="cr-voucher">${LTCR.esc(d.formal_pen.voucher)}</span>` : "");
      } else if (d.shadow) {
        pen = `影子渗透 ${LTCR.esc(d.shadow.shadow_no)} · <span class="cr-voucher">${LTCR.esc(d.shadow.voucher)}</span>`;
      } else {
        pen = "无正式渗透 / 无影子";
      }
      return `<div class="cr-card" data-drum="${LTCR.esc(d.drum_no)}" tabindex="0" role="button" aria-label="查看 ${LTCR.esc(d.drum_no)} 读点详情">
        <div class="cr-card-head">
          <span class="cr-drum-no">${LTCR.esc(d.drum_no)}</span>
          ${LTCR.lamp(d.cr_lamp, d.low ? "低铬·封账" : "越线·达标")}
        </div>
        <div class="cr-pointer">
          <span class="cr-value">${d.chrome_pct == null ? "—" : LTCR.esc(String(d.chrome_pct))}</span>
          <span class="cr-unit">% 铬指针 / 门槛 ${LTCR.esc(String(board.threshold))}%</span>
        </div>
        <div class="cr-meter ${ok ? "ok" : ""}"><i style="width:${ratio}%"></i></div>
        <div class="cr-baffle ${ok ? "ok" : ""}">${LTCR.esc(d.baffle)}</div>
        <div class="cr-meta">皮号 ${LTCR.esc(d.hide_lot || "—")} · 鼓态 ${LTCR.esc(d.status || "—")}<br/>${pen}</div>
      </div>`;
    }).join("") + "</div>";
    el.querySelectorAll(".cr-card").forEach((card) => {
      const open = () => {
        el.querySelectorAll(".cr-card").forEach((c) => c.classList.remove("selected"));
        card.classList.add("selected");
        if (typeof onSelect === "function") onSelect(card.dataset.drum);
      };
      card.addEventListener("click", open);
      card.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); }
      });
    });
  };

  /* ---------- 读点详情（详情面：同一合同对象） ---------- */
  LTCR.renderDetail = function (el, d) {
    if (!el) return;
    if (!d) { el.innerHTML = '<p class="muted">点击上方任一读点卡片，查看该鼓的铬指针、挡板文案、渗透边与配色灯详情。</p>'; return; }
    const rows = [
      ["鼓号", d.drum_no],
      ["皮号", d.hide_lot || "—"],
      ["读点记录 id", d.id == null ? "—" : d.id],
      ["铬指针", d.chrome_pct == null ? "无读点" : d.chrome_pct + " %"],
      ["越线门槛", d.threshold + " %"],
      ["铬态", d.cr_state === "ok" ? "越线达标" : "低铬（标记由指针派生，状态洗不掉）"],
      ["读点状态", d.status || "—"],
      ["录入人", d.actor || "—"],
      ["更新时间", d.updated_at || d.created_at || "—"],
    ];
    el.innerHTML =
      '<dl class="cr-kv">' + rows.map(([k, v]) => `<dt>${LTCR.esc(k)}</dt><dd>${LTCR.esc(String(v))}</dd>`).join("") + "</dl>" +
      `<div class="cr-baffle ${d.cr_lamp === "green" ? "ok" : ""}" style="margin-top:10px">${LTCR.esc(d.baffle)}</div>` +
      `<div class="cr-meta" style="margin-top:8px">染色配色灯：${LTCR.lamp(d.tint_lamp)} ${LTCR.esc(d.tint_reason || "")}<br/>` +
      `干燥预审：${LTCR.lamp(d.dry_lit ? "green" : "red", d.dry_lit ? "点亮" : "不点亮")}</div>` +
      `<pre class="mono" style="margin-top:8px;max-height:260px;overflow:auto">${LTCR.esc(JSON.stringify(d, null, 2))}</pre>`;
  };

  /* ---------- 复鞣策略抽屉（策略面：甲/乙形态择定 + 提交） ---------- */
  LTCR.renderStrategy = function (el, board, refresh) {
    if (!el) return;
    const low = (board.drums || []).filter((d) => d.low);
    if (!low.length) {
      el.innerHTML = '<p><span class="chip cr-green">全部转鼓读点均已越门槛，无低铬待处置鼓；常规中和按 A 口径落账即可。</span></p>';
      return;
    }
    el.innerHTML = low.map((d) => `
      <div class="cr-drawer" style="margin-bottom:12px" data-drum="${LTCR.esc(d.drum_no)}">
        <div class="cr-card-head">
          <span class="cr-drum-no">复鞣策略抽屉 · ${LTCR.esc(d.drum_no)}</span>
          ${LTCR.lamp("red", `铬 ${d.chrome_pct == null ? "—" : d.chrome_pct}% &lt; 门槛 ${board.threshold}%`)}
        </div>
        <div class="cr-baffle">${LTCR.esc(d.baffle)}</div>
        <form class="cr-strategy-form" data-drum="${LTCR.esc(d.drum_no)}" style="margin-top:8px">
          <label>中和单号<input name="neut_no" required placeholder="如 NEUT-06A" /></label>
          <label>复鞣比例%<input name="retan_pct" type="number" step="0.1" required value="3.0" /></label>
          <div class="cr-form-row" style="grid-column:1/-1">
            <button type="submit" class="cr-btn-a" data-form="A">甲 · 缺铬整笔回撤（硬封）</button>
            <button type="submit" class="cr-btn-b" data-form="B">乙 · 旁路账册 + 影子渗透</button>
          </div>
          <p class="muted" style="font-size:12px;margin:2px 0 0;grid-column:1/-1">
            甲：低铬下服务端同事务回撤，渗透主表零增并返回 LOW_CHROME；乙：心愿写旁路账册、凭凭证物化影子条，主中和不改，越线对账转正后染色才改读达标集合。
          </p>
        </form>
        <div class="cr-strategy-msg muted" style="margin-top:6px;font-size:12.5px"></div>
      </div>`).join("");

    el.querySelectorAll(".cr-strategy-form").forEach((form) => {
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const submitter = e.submitter;
        const formCode = submitter && submitter.dataset.form ? submitter.dataset.form : "A";
        const fd = new FormData(form);
        const msg = form.parentElement.querySelector(".cr-strategy-msg");
        const body = {
          neut_no: String(fd.get("neut_no") || "").trim(),
          drum_no: form.dataset.drum,
          retan_pct: Number(fd.get("retan_pct")),
          form: formCode,
          note: `策略抽屉 ${formCode} 形态`,
        };
        msg.textContent = "提交中…";
        try {
          const data = await LT.post("/api/neuts/penetrate", body);
          const item = data.item || {};
          if (item.outcome === "shadowed") {
            msg.innerHTML = `<span style="color:#9ccb86">乙已落旁路账册：影子 ${LTCR.esc(item.shadow.shadow_no)}，凭证 <span class="cr-voucher">${LTCR.esc(item.shadow.voucher)}</span>；主中和未改，越线后由对账转正。</span>`;
          } else {
            msg.innerHTML = `<span style="color:#9ccb86">甲口径正式渗透已落账：${LTCR.esc((item.neutral && item.neutral.neut_no) || body.neut_no)}（同鼓号唯一一笔）。</span>`;
          }
          if (typeof refresh === "function") await refresh();
        } catch (ex) {
          msg.innerHTML = `<span style="color:#e89a8c">${LTCR.esc(ex.message || String(ex))} —— 门闩拦截，渗透主表零增。</span>`;
          if (typeof refresh === "function") await refresh();
        }
      });
    });
  };

  /* ---------- 中和渗透账（账册面：正式行铬标记 + 影子/心愿账 + 转正/沉轨） ---------- */
  LTCR.renderPenLedger = function (el, payload, actions) {
    if (!el || !payload) return;
    const board = payload.board || { drums: [] };
    const shadows = payload.shadows || [];
    const wishes = payload.wishes || [];
    const formalRows = (board.drums || []).filter((d) => d.formal_pen);
    const shadowActive = shadows.filter((s) => s.status === "shadow");
    const shadowHistory = shadows.filter((s) => s.status !== "shadow");

    const formalHtml = formalRows.length ? `<table>
      <thead><tr><th>鼓号</th><th>正式中和号</th><th>来源</th><th>凭证</th><th>落账铬针</th><th>低铬标记</th><th>配色灯</th></tr></thead>
      <tbody>${formalRows.map((d) => `<tr>
        <td>${LTCR.esc(d.drum_no)}</td>
        <td>${LTCR.esc(d.formal_pen.neut_no)}</td>
        <td>${LTCR.esc(d.formal_pen.source || "direct")}</td>
        <td>${d.formal_pen.voucher ? `<span class="cr-voucher">${LTCR.esc(d.formal_pen.voucher)}</span>` : "—"}</td>
        <td>${d.formal_pen.chrome_at_post == null ? "—" : LTCR.esc(String(d.formal_pen.chrome_at_post))}%</td>
        <td>${LTCR.lamp(d.cr_lamp, d.low ? "低铬不洗抬" : "达标")}</td>
        <td>${LTCR.lamp(d.tint_lamp, d.tint_lamp === "green" ? "可配色" : "红")}</td>
      </tr>`).join("")}</tbody></table>`
      : '<p class="muted">渗透主表暂无带边正式行（低铬甲拦截 / 乙影子未转正均不入此表）。</p>';

    const shadowRow = (s, history) => `<tr class="${history ? "cr-track-history" : ""}">
      <td>${LTCR.esc(s.shadow_no)}</td>
      <td><span class="cr-voucher">${LTCR.esc(s.voucher)}</span></td>
      <td>${LTCR.esc(s.drum_no)}</td>
      <td>${LTCR.esc(s.neut_no || "—")}</td>
      <td>${s.chrome_at_wish == null ? "—" : LTCR.esc(String(s.chrome_at_wish))}%</td>
      <td>${s.status === "shadow" ? '<span class="chip cr-red">影子在途</span>'
        : s.status === "promoted" ? '<span class="chip cr-green">已转正</span>'
        : '<span class="chip cr-history">沉只读历史</span>'}</td>
      <td>${s.status === "shadow"
        ? `<button type="button" class="cr-btn-ghost" data-act="promote" data-id="${s.id}">越线对账转正</button>
           <button type="button" class="cr-btn-ghost" data-act="sink" data-id="${s.id}" style="margin-left:6px">沉只读历史轨</button>`
        : "—"}</td>
    </tr>`;

    const shadowHtml = `<h3 style="margin:14px 0 6px">影子渗透条（乙 · 凭证物化；影子不得作正式引用）</h3>` +
      (shadows.length ? `<table><thead><tr><th>影子号</th><th>凭证</th><th>鼓号</th><th>中和心愿号</th><th>许愿铬针</th><th>状态</th><th>操作</th></tr></thead>
        <tbody>${shadowActive.map((s) => shadowRow(s, false)).join("")}${shadowHistory.map((s) => shadowRow(s, true)).join("")}</tbody></table>`
        : '<p class="muted">暂无影子渗透条。</p>');

    const wishHtml = `<h3 style="margin:14px 0 6px">旁路账册 neut_wish（中和心愿）</h3>` +
      (wishes.length ? `<table><thead><tr><th>心愿号</th><th>凭证</th><th>鼓号</th><th>中和号</th><th>比例</th><th>状态</th><th>录入人</th></tr></thead>
        <tbody>${wishes.map((w) => `<tr><td>${LTCR.esc(w.wish_no)}</td><td><span class="cr-voucher">${LTCR.esc(w.voucher)}</span></td>
        <td>${LTCR.esc(w.drum_no)}</td><td>${LTCR.esc(w.neut_no || "—")}</td><td>${LTCR.esc(String(w.retan_pct))}</td>
        <td><span class="chip ${w.status === "promoted" ? "cr-green" : w.status === "sunk" ? "cr-history" : "cr-red"}">${LTCR.esc(w.status)}</span></td>
        <td>${LTCR.esc(w.actor || "—")}</td></tr>`).join("")}</tbody></table>`
        : '<p class="muted">暂无旁路心愿账。</p>');

    el.innerHTML = formalHtml + shadowHtml + wishHtml;
    el.querySelectorAll("button[data-act]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        if (!actions) return;
        const id = btn.dataset.id;
        try {
          if (btn.dataset.act === "promote" && actions.promote) await actions.promote(id);
          if (btn.dataset.act === "sink" && actions.sink) await actions.sink(id);
        } catch (ex) {
          LT.flash(ex, true);
        }
      });
    });
  };

  /* ---------- 染色等候队列 + 配色灯 ---------- */
  LTCR.renderTintQueue = function (el, q) {
    if (!el || !q) return;
    const rows = q.queue || [];
    const colorable = q.colorable || [];
    const summary = q.summary || {};
    el.innerHTML =
      `<div class="cr-section-title" style="margin-bottom:8px">
         ${LTCR.lamp("green", `可下料 ${summary.green ?? 0}`)}
         ${LTCR.lamp("red", `拦截 ${summary.red ?? 0}`)}
         <span class="muted" style="font-size:12.5px">铬门槛 ${LTCR.esc(String(q.threshold))}% · 可配色皮集合 ${colorable.length} 张</span>
       </div>` +
      `<div class="cr-board" style="grid-template-columns:repeat(auto-fill,minmax(230px,1fr));margin-bottom:10px">` +
      (colorable.length
        ? colorable.map((c) => `<div class="cr-card">
             <div class="cr-card-head"><span class="cr-drum-no">${LTCR.esc(c.drum_no)}</span>${LTCR.lamp("green")}</div>
             <div class="cr-meta">皮号 ${LTCR.esc(c.hide_lot || "—")} · 铬 ${LTCR.esc(String(c.chrome_pct))}%<br/>正式渗透 ${LTCR.esc(c.neut_no)} · ${LTCR.esc(c.source || "direct")}</div>
           </div>`).join("")
        : '<p class="muted">可配色皮集合为空：低铬皮与未转正影子一律拉不到，配料不得按空铬口径展开。</p>') +
      `</div>
       <table class="cr-queue"><thead><tr><th>染色单</th><th>鼓号</th><th>脂肪%</th><th>状态</th><th>配色灯</th><th>口径原因</th></tr></thead><tbody>` +
      rows.map((r) => `<tr>
        <td>${LTCR.esc(r.dye_no)}</td><td>${LTCR.esc(r.drum_no)}</td><td>${LTCR.esc(String(r.fat_pct))}</td>
        <td>${LTCR.esc(r.status)}</td><td>${LTCR.lamp(r.lamp, r.ready ? "可下料绿" : "禁止下料红")}</td>
        <td class="muted">${LTCR.esc(r.reason || "")}</td></tr>`).join("") +
      `</tbody></table>`;
  };

  /* ---------- 干燥定型预审灯 ---------- */
  LTCR.renderDryPrecheck = function (el, data) {
    if (!el || !data) return;
    const items = data.items || [];
    el.innerHTML =
      `<div class="cr-section-title" style="margin-bottom:8px">
         ${LTCR.lamp("green", `预审点亮 ${data.summary ? data.summary.lit : 0}`)}
         ${LTCR.lamp("red", `不点亮 ${data.summary ? data.summary.dark : 0}`)}
         <span class="muted" style="font-size:12.5px">干燥预审与铬门/正式渗透同码</span>
       </div>` +
      (items.length ? `<table><thead><tr><th>干燥单</th><th>鼓号</th><th>水分%</th><th>状态</th><th>预审灯</th><th>原因</th></tr></thead><tbody>` +
        items.map((x) => `<tr><td>${LTCR.esc(x.dry_no)}</td><td>${LTCR.esc(x.drum_no)}</td>
          <td>${LTCR.esc(String(x.moisture_pct))}</td><td>${LTCR.esc(x.status)}</td>
          <td>${LTCR.lamp(x.lamp, x.lit ? "点亮" : "不点亮")}</td>
          <td class="muted">${LTCR.esc(x.reason || "")}</td></tr>`).join("") +
        `</tbody></table>` : '<p class="muted">暂无干燥记录。</p>');
  };

  window.LTCR = LTCR;
})();
