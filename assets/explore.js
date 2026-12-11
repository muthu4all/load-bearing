/* Load-Bearing · "Survey an app" explorer. Reads survey.json from script.lb-data inside #lbx, uses engine.js (window.LB)
   for every rule, and draws the app as a building. No libraries; nothing leaves the page. MIT licensed. */
(function () {
  "use strict";
  var host = document.getElementById("lbx");
  if (!host || !window.LB) return;
  var D = JSON.parse(host.querySelector("script.lb-data").textContent);
  var LB = window.LB;
  var CHECK = {}; D.checks.forEach(function (c) { CHECK[c.id] = c; });
  var WALLS = D.checks.filter(function (c) { return c.group === "wall"; });
  var FITS = D.checks.filter(function (c) { return c.group === "fit"; });
  var LEVEL = ["var(--red)", "#D9622B", "var(--amber)", "#4E9A66", "var(--ok)"];
  var BLANK = { id: "my-app", org: "Your organization", name: "Your app", stack: "Your stack", since: 2015, blurb: "Start at 2 for everything (holds today, not for agents) and move each check to what you actually find.", industry: "" };
  var st = { app: null, s: {}, source: {}, scan: null, focus: null };

  function esc(x) { return String(x).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); }
  function el(tag, cls, html) { var e = document.createElement(tag); if (cls) e.className = cls; if (html !== undefined) e.innerHTML = html; return e; }

  /* ---------- layout ---------- */
  host.innerHTML = "";
  var bar = el("div", "lbx-bar");
  bar.innerHTML = '<div class="lbx-apps" role="group" aria-label="Choose an app"></div>' +
    '<label class="btn lbx-load">Load a scan file<input type="file" accept=".json,application/json" hidden></label>';
  var note = el("div", "lbx-note"); note.hidden = true; note.setAttribute("role", "status");
  var intro = el("div", "lbx-intro");
  var grid = el("div", "lbx-grid");
  var list = el("ol", "lbx-checks");
  var side = el("div", "lbx-side");
  side.innerHTML = '<div class="lbx-verdict" aria-live="polite"></div><figure class="lbx-fig"></figure>';
  grid.appendChild(list); grid.appendChild(side);
  var stressH = el("h3", "lbx-h", "Seven stress tests <span class=\"muted small\">· pick one to see what it leans on</span>");
  var stress = el("div", "lbx-stress");
  var scene = el("p", "lbx-scene");
  var cardH = el("h3", "lbx-h", "The verdict card");
  var card = el("div", "lbx-card");
  var dl = el("div", "actions lbx-dl");
  dl.innerHTML = '<button type="button" class="btn primary" data-dl="survey">Download the survey report</button>' +
    '<button type="button" class="btn" data-dl="verdict">Download the verdict card</button>' +
    '<button type="button" class="btn" data-print>Print the card</button>';
  var fine = el("p", "muted small lbx-fine", "Downloads follow the open <a href=\"../spec/\">spec</a>. Scores you set here are marked as self-assessed: a real survey adds evidence for every score from 3 up and a person's signature.");
  [bar, note, intro, grid, stressH, stress, scene, cardH, card, dl, fine].forEach(function (n) { host.appendChild(n); });

  var appsBox = bar.querySelector(".lbx-apps");
  D.apps.concat([BLANK]).forEach(function (a) {
    var b = el("button", "chip", "<b>" + esc(a.org === BLANK.org ? "Blank" : a.org) + "</b><span>" + esc(a.org === BLANK.org ? "score your own" : a.name) + "</span>");
    b.type = "button"; b.dataset.app = a.id;
    b.addEventListener("click", function () { pick(a.id, true); });
    appsBox.appendChild(b);
  });

  D.checks.forEach(function (c, i) {
    var li = el("li", "lbx-check " + c.group);
    li.dataset.check = c.id;
    var seg = "";
    for (var k = 0; k <= 4; k++) seg += '<button type="button" class="seg l' + k + '" data-score="' + k + '" aria-label="' + esc(c.name) + ': score ' + k + ', ' + esc(D.levels[k].name) + '">' + k + "</button>";
    li.innerHTML = '<div class="lbx-row"><div class="lbx-name"><span class="tag ' + (c.group === "wall" ? "wall-tag" : "fit-tag") + '">' + (c.group === "wall" ? "Wall" : "Fit-out") + "</span>" +
      "<b>" + (i + 1) + ". " + esc(c.name) + '</b><span class="lbx-src"></span></div><div class="lbx-seg" role="group" aria-label="' + esc(c.name) + ' score">' + seg + "</div></div>" +
      '<p class="lbx-means"></p>';
    li.querySelector(".lbx-seg").addEventListener("click", function (e) {
      var b = e.target.closest("button[data-score]"); if (!b) return;
      st.s[c.id] = +b.dataset.score;
      if (st.source[c.id] === "scanner") st.source[c.id] = "both";
      render();
    });
    list.appendChild(li);
  });

  D.stress.forEach(function (t) {
    var b = el("button", "stress-b"); b.type = "button"; b.dataset.stress = t.id;
    b.innerHTML = '<span class="res"></span><b>' + esc(t.name) + "</b>";
    b.addEventListener("click", function () { st.focus = st.focus === t.id ? null : t.id; render(); });
    stress.appendChild(b);
  });

  /* ---------- the building ---------- */
  function building(s, focus) {
    var w = 900, o = [], lean = focus ? D.stress.filter(function (t) { return t.id === focus; })[0].checks : [];
    var res = focus ? LB.stress(D, s).filter(function (t) { return t.id === focus; })[0].result : null;
    var hot = res === "fails" ? "var(--red)" : res === "strains" ? "var(--amber)" : "var(--ok)";
    o.push('<svg viewBox="0 0 ' + w + ' 600" role="img" aria-label="The app as a building: wall columns carry the agent traffic; cracked columns score 1 or less." xmlns="http://www.w3.org/2000/svg">');
    o.push(txt(w / 2, 34, focus ? D.stress.filter(function (t) { return t.id === focus; })[0].name : "Agent traffic", 28, "var(--acc)", 700, "var(--f-serif)", "middle"));
    for (var i = 0; i < 11; i++) {
      var x = 90 + i * (w - 180) / 10;
      o.push('<path d="M' + x + ' 52 V96" style="stroke:var(--acc)" stroke-width="3" stroke-linecap="round"/><path d="M' + (x - 7) + ' 88 L' + x + ' 100 L' + (x + 7) + ' 88" style="fill:none;stroke:var(--acc)" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>');
    }
    var sag = WALLS.some(function (c) { return s[c.id] === 0; }) ? 10 : 0;
    o.push('<path d="M50 106 H' + (w - 50) + ' V140 H50 Z" style="fill:var(--ink)"' + (sag ? ' transform="rotate(1.1 450 120)"' : "") + "/>");
    WALLS.forEach(function (c, i) {
      var x = 110 + i * (w - 220) / 4, v = s[c.id];
      o.push('<rect x="' + (x - 30) + '" y="140" width="60" height="230" rx="2" style="fill:' + LEVEL[v] + '"/>');
      if (v <= 1) o.push('<path d="M' + (x - 4) + ' 150 L' + (x + 10) + ' 190 L' + (x - 8) + ' 225 L' + (x + 9) + ' 262 L' + (x - 6) + ' 300 L' + (x + 6) + ' 340" style="fill:none;stroke:var(--paper)" stroke-width="' + (v === 0 ? 5 : 3) + '" stroke-linejoin="round"/>');
      if (v === 0) o.push('<rect x="' + (x - 32) + '" y="246" width="64" height="16" style="fill:var(--paper)"/>');
      if (lean.indexOf(c.id) >= 0) o.push('<rect x="' + (x - 40) + '" y="130" width="80" height="250" rx="8" style="fill:none;stroke:' + hot + '" stroke-width="5" stroke-dasharray="10 6"/>');
      o.push(txt(x, 404, c.short, 25, "var(--ink)", 650, "var(--f-sans)", "middle"));
      o.push(txt(x, 434, v + "/4", 22, "var(--ink-2)", 600, "var(--f-mono)", "middle"));
    });
    o.push('<path d="M30 372 H' + (w - 30) + '" style="stroke:var(--ink)" stroke-width="3"/>');
    for (var g = 0; g < w - 60; g += 22) o.push('<path d="M' + (40 + g) + ' 372 l-12 12" style="stroke:var(--rule-2)" stroke-width="2"/>');
    o.push(txt(50, 474, "FIT-OUT", 19, "var(--ink-2)", 700, "var(--f-mono)", "start"));
    var rw = (w - 100 - 4 * 14) / 5;
    FITS.forEach(function (c, i) {
      var x = 50 + i * (rw + 14), v = s[c.id], on = lean.indexOf(c.id) >= 0;
      o.push('<rect x="' + x + '" y="484" width="' + rw + '" height="86" rx="10" style="fill:var(--sheet-2);stroke:' + (on ? hot : "var(--rule-2)") + '" stroke-width="' + (on ? 5 : 1.5) + '"' + (on ? ' stroke-dasharray="10 6"' : "") + "/>");
      o.push('<rect x="' + x + '" y="484" width="' + (rw * v / 4).toFixed(1) + '" height="8" rx="4" style="fill:' + LEVEL[v] + '"/>');
      o.push(txt(x + rw / 2, 528, c.short, 24, "var(--ink)", 650, "var(--f-sans)", "middle"));
      o.push(txt(x + rw / 2, 558, v + "/4", 21, "var(--ink-2)", 600, "var(--f-mono)", "middle"));
    });
    o.push("</svg>");
    return o.join("");
  }
  function txt(x, y, s, size, fill, weight, font, anchor) {
    return '<text x="' + x + '" y="' + y + '" font-size="' + size + '" font-weight="' + weight + '" text-anchor="' + anchor + '" style="fill:' + fill + ';font-family:' + font + '">' + esc(s) + "</text>";
  }

  /* ---------- render ---------- */
  function names(ids) { return ids.map(function (i) { return CHECK[i].short.toLowerCase(); }); }
  function joinAnd(a) { return a.length < 2 ? a.join("") : a.slice(0, -1).join(", ") + " and " + a[a.length - 1]; }
  function why(v) {
    if (v.rule === 1) return "A wall fails with no path: " + joinAnd(names(v.because)) + ".";
    if (v.rule === 2) return "A wall fails, but the fix is known: " + joinAnd(names(v.because)) + ".";
    if (v.rule === 3) return "Nobody and nothing can pin today's behavior: tests and people are both at 0.";
    if (v.rule === 4) return "The walls hold. Below 3: " + joinAnd(names(v.because)) + ".";
    return "Every check is at 3 or more.";
  }

  function render() {
    var s = st.s, v = LB.verdict(D, s), S = LB.stress(D, s), app = st.app;
    appsBox.querySelectorAll(".chip").forEach(function (b) { b.setAttribute("aria-pressed", b.dataset.app === app.id ? "true" : "false"); });
    intro.innerHTML = "<p><b>" + esc(app.org) + " · " + esc(app.name) + "</b> <span class=\"muted\">" + esc(app.stack) + ", since " + app.since + ".</span> " + esc(app.blurb) + "</p>";
    list.querySelectorAll(".lbx-check").forEach(function (li) {
      var id = li.dataset.check, c = CHECK[id], k = s[id];
      li.querySelectorAll(".seg").forEach(function (b) { b.setAttribute("aria-pressed", +b.dataset.score === k ? "true" : "false"); });
      li.querySelector(".lbx-means").innerHTML = '<span class="lvl-name">' + esc(D.levels[k].name) + ".</span> " + esc(c.levels[k].means);
      var src = st.source[id];
      li.querySelector(".lbx-src").textContent = src === "scanner" ? "from scan" : src === "both" ? "scan, adjusted" : (st.scan && st.scan.not_seen.indexOf(id) >= 0 ? "needs a person" : "");
      li.classList.toggle("lean", !!st.focus && D.stress.filter(function (t) { return t.id === st.focus; })[0].checks.indexOf(id) >= 0);
      li.classList.toggle("weak", k <= 1);
    });
    var V = D.verdicts[v.decision];
    side.querySelector(".lbx-verdict").className = "lbx-verdict v-" + v.decision;
    side.querySelector(".lbx-verdict").innerHTML = '<div class="k">Verdict</div><div class="vbig">' + V.name + "</div><p class=\"vline\">" + esc(V.line) + "</p><p class=\"vwhy\">Rule " + v.rule + ": " + esc(why(v)) + "</p>";
    side.querySelector(".lbx-fig").innerHTML = building(s, st.focus);
    stress.querySelectorAll(".stress-b").forEach(function (b) {
      var r = S.filter(function (t) { return t.id === b.dataset.stress; })[0];
      b.className = "stress-b r-" + r.result + (st.focus === r.id ? " on" : "");
      b.setAttribute("aria-pressed", st.focus === r.id ? "true" : "false");
      b.querySelector(".res").textContent = r.result;
    });
    if (st.focus) {
      var t = D.stress.filter(function (x) { return x.id === st.focus; })[0], r = S.filter(function (x) { return x.id === st.focus; })[0];
      scene.innerHTML = "<b>" + esc(t.name) + ".</b> " + esc(t.scene) + ' It leans on ' + esc(joinAnd(names(t.checks))) + '. <span class="' + r.result + '">It ' + r.result + "</span>" +
        (r.result === "holds" ? "." : ", because " + esc(joinAnd(names(r.weakest))) + " scores " + s[r.weakest[0]] + ".");
    } else {
      var n = { holds: 0, strains: 0, fails: 0 }; S.forEach(function (x) { n[x.result]++; });
      scene.innerHTML = '<span class="holds">' + n.holds + " hold</span> · <span class=\"strains\">" + n.strains + " strain</span> · <span class=\"fails\">" + n.fails + " fail</span>. Each test fails if the weakest check it leans on scores 1 or less, and strains at 2.";
    }
    renderCard(v, S);
    if (history.replaceState) history.replaceState(null, "", "#" + app.id);
  }

  function today() { var d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); }

  function renderCard(v, S) {
    var s = st.s, app = st.app, V = D.verdicts[v.decision], n = { holds: 0, strains: 0, fails: 0 };
    S.forEach(function (x) { n[x.result]++; });
    var acts = LB.actions(D, s, 3), re = LB.addMonths(today(), V.resurvey_months);
    var cell = function (c) { return '<div class="cc"><span class="lvl l' + s[c.id] + '">' + s[c.id] + "</span><span>" + esc(c.short) + "</span></div>"; };
    card.className = "lbx-card v-" + v.decision;
    card.innerHTML =
      '<div class="ch"><div><div class="k">Verdict card · ' + esc(today()) + "</div><h4>" + esc(app.org) + " · " + esc(app.name) + "</h4><p class=\"muted\">" + esc(app.stack) + ", since " + app.since + "</p></div>" +
      '<div class="stamp">' + V.name + "</div></div>" +
      '<p class="cline">' + esc(V.line) + "</p>" +
      '<div class="cgrid"><div><div class="k">Walls</div>' + WALLS.map(cell).join("") + "</div><div><div class=\"k\">Fit-out</div>" + FITS.map(cell).join("") + "</div>" +
      '<div><div class="k">Stress tests</div><div class="sn"><span class="holds">' + n.holds + '</span> hold</div><div class="sn"><span class="strains">' + n.strains + '</span> strain</div><div class="sn"><span class="fails">' + n.fails + "</span> fail</div></div></div>" +
      (acts.length ? '<div class="k">Next three steps</div><ol class="cacts">' + acts.map(function (a) { return "<li><b>" + esc(CHECK[a.check].short) + ":</b> " + esc(a.action) + "</li>"; }).join("") + "</ol>" : "") +
      '<p class="cfoot">Survey again by <b>' + (re || "the time the replacement is surveyed") + "</b> · self-assessed in the Load-Bearing explorer, not signed</p>";
  }

  /* ---------- choose an app ---------- */
  function pick(id, scroll) {
    var a = D.apps.filter(function (x) { return x.id === id; })[0];
    st.app = a || BLANK; st.scan = null; st.focus = null; st.source = {}; note.hidden = true;
    D.checks.forEach(function (c) { st.s[c.id] = a ? a.scores[c.id] : 2; st.source[c.id] = "person"; });
    render();
    if (scroll && window.innerWidth < 900) intro.scrollIntoView({ block: "start", behavior: "smooth" });
  }

  /* ---------- load a scan ---------- */
  bar.querySelector("input[type=file]").addEventListener("change", function (e) {
    var f = e.target.files && e.target.files[0]; if (!f) return;
    var rd = new FileReader();
    rd.onload = function () {
      var j;
      try { j = JSON.parse(rd.result); } catch (err) { return say("That file isn't JSON. Load the <code>.scan.json</code> file lb-scan wrote.", true); }
      if (!j || j.spec !== "load-bearing/scan-result" || !j.checks) return say("That JSON isn't a Load-Bearing scan result (its <code>spec</code> should be <code>load-bearing/scan-result</code>).", true);
      st.app = { id: String((j.target && j.target.name) || "scanned-app").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "scanned-app",
                 org: "Your organization", name: (j.target && j.target.name) || "Scanned app", stack: "Scanned by " + (j.tool ? j.tool.name + " " + j.tool.version : "a scanner"),
                 since: new Date().getFullYear(), blurb: "Scores from the scan are a starting point. Checks the scanner can't see start at 2; set them from what you know." };
      st.scan = { not_seen: j.not_seen || [] }; st.focus = null;
      D.checks.forEach(function (c) {
        var sig = j.checks[c.id];
        if (sig && typeof sig.suggested_score === "number") { st.s[c.id] = Math.max(0, Math.min(3, sig.suggested_score | 0)); st.source[c.id] = "scanner"; }
        else { st.s[c.id] = 2; st.source[c.id] = "person"; }
      });
      var nf = (j.findings || []).length, seen = Object.keys(j.checks).length;
      say("Loaded a scan of <b>" + esc(st.app.name) + "</b>: " + seen + " checks scored, " + nf + " finding" + (nf === 1 ? "" : "s") + ". " +
          (st.scan.not_seen.length ? "Still need a person: " + esc(joinAnd(names(st.scan.not_seen))) + "." : ""), false);
      render();
    };
    rd.readAsText(f);
    e.target.value = "";
  });
  function say(html, bad) { note.innerHTML = html; note.className = "lbx-note" + (bad ? " bad" : ""); note.hidden = false; }

  /* ---------- downloads ---------- */
  function reportDoc() {
    var ev = {}, src = {};
    D.checks.forEach(function (c) {
      src[c.id] = st.s[c.id] === 4 && st.source[c.id] === "scanner" ? "both" : st.source[c.id];
      ev[c.id] = st.s[c.id] >= 3 ? ["Self-assessed in the Load-Bearing explorer; replace with real evidence before signing."] : [];
    });
    return LB.report(D, st.app, st.s, { surveyed_on: today(), evidence: ev, source: src, surveyors: [{ role: "Self-assessment (explorer)" }],
      scope: "Not yet written: one sentence on what agents will do with this app." });
  }
  function save(name, text) {
    var a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type: "application/json" }));
    a.download = name; document.body.appendChild(a); a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 500);
  }
  function hex(buf) { return Array.prototype.map.call(new Uint8Array(buf), function (b) { return ("0" + b.toString(16)).slice(-2); }).join(""); }
  dl.addEventListener("click", function (e) {
    var b = e.target.closest("button"); if (!b) return;
    if (b.hasAttribute("data-print")) { document.body.classList.add("print-card"); window.print(); setTimeout(function () { document.body.classList.remove("print-card"); }, 500); return; }
    var r = reportDoc(), text = JSON.stringify(r, null, 2) + "\n";
    if (b.dataset.dl === "survey") return save(st.app.id + ".survey.json", text);
    if (!(window.crypto && crypto.subtle)) return say("This browser can't compute the report's SHA-256 here. Download the survey report instead.", true);
    crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)).then(function (h) {
      save(st.app.id + ".verdict.json", JSON.stringify(LB.card(D, r, hex(h)), null, 2) + "\n");
    });
  });
  window.addEventListener("lb:theme", render);

  var start = (location.hash || "").slice(1);
  pick(D.apps.some(function (a) { return a.id === start; }) || start === BLANK.id ? start : D.apps[0].id, false);
  host.setAttribute("data-ready", "1");
  window.__lb = { pick: pick, state: st };
})();
