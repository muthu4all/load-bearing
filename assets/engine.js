/* Load-Bearing survey engine v0.1. The five verdict rules, the seven stress tests, next actions, and the
   survey-report / verdict-card documents. Works in the browser (window.LB) and in Node (module.exports).
   D is survey.json; s maps each check id to a score 0-4. MIT licensed. */
(function (root) {
  "use strict";

  function walls(D) { return D.checks.filter(function (c) { return c.group === "wall"; }); }

  /* The five rules, in order. The first that fires decides. */
  function verdict(D, s) {
    var w = walls(D), ids = function (a) { return a.map(function (c) { return c.id; }); };
    var w0 = w.filter(function (c) { return s[c.id] === 0; });
    if (w0.length) return { decision: "replace", rule: 1, because: ids(w0) };
    var w1 = w.filter(function (c) { return s[c.id] === 1; });
    if (w1.length) return { decision: "upgrade", rule: 2, because: ids(w1) };
    if (s.tests === 0 && s.people === 0) return { decision: "upgrade", rule: 3, because: ["tests", "people"] };
    var low = D.checks.filter(function (c) { return s[c.id] < 3; });
    if (low.length) return { decision: "wrap", rule: 4, because: ids(low) };
    return { decision: "keep", rule: 5, because: [] };
  }

  /* Each stress test leans on a few checks: fails if the weakest is 1 or less, strains at 2, holds at 3 or more. */
  function stress(D, s) {
    return D.stress.map(function (t) {
      var m = Math.min.apply(null, t.checks.map(function (c) { return s[c]; }));
      return { id: t.id, result: m <= 1 ? "fails" : m <= 2 ? "strains" : "holds",
               weakest: t.checks.filter(function (c) { return s[c] === m; }) };
    });
  }

  /* Next steps: lowest scores first; on a tie, walls before fit-out, then survey order. A 4 needs no action. */
  function actions(D, s, n) {
    var rows = D.checks.map(function (c, i) { return { c: c, i: i }; })
      .filter(function (x) { return s[x.c.id] < 4; })
      .sort(function (a, b) {
        return (s[a.c.id] - s[b.c.id]) ||
          ((a.c.group === b.c.group) ? 0 : (a.c.group === "wall" ? -1 : 1)) || (a.i - b.i);
      });
    if (n) rows = rows.slice(0, n);
    return rows.map(function (x) { return { check: x.c.id, action: x.c.levels[s[x.c.id]].next }; });
  }

  function addMonths(iso, m) {
    if (m === null || m === undefined) return null;
    var p = iso.split("-").map(Number), y = p[0], mo = p[1] - 1 + m, d = p[2];
    y += Math.floor(mo / 12); mo = ((mo % 12) + 12) % 12;
    var last = new Date(Date.UTC(y, mo + 1, 0)).getUTCDate();
    var dt = new Date(Date.UTC(y, mo, Math.min(d, last)));
    return dt.toISOString().slice(0, 10);
  }

  /* A survey-report document (spec/schemas/survey-report.schema.json). opt: surveyed_on, surveyors, scope,
     evidence {check: [..]}, source {check: "person"|"scanner"|"both"}, notes {check: ".."}, scan_refs, owner. */
  function report(D, app, s, opt) {
    opt = opt || {};
    var on = opt.surveyed_on, v = verdict(D, s), checks = {};
    D.checks.forEach(function (c) {
      var e = { score: s[c.id], evidence: (opt.evidence && opt.evidence[c.id]) || [], source: (opt.source && opt.source[c.id]) || "person" };
      if (opt.notes && opt.notes[c.id]) e.notes = opt.notes[c.id];
      checks[c.id] = e;
    });
    var r = { spec: "load-bearing/survey-report", version: D.version,
      app: { id: app.id, name: app.name, org: app.org, industry: app.industry, stack: app.stack, since: app.since },
      surveyed_on: on, surveyors: opt.surveyors || [{ role: "Lead surveyor" }],
      scope: opt.scope || "Agents read from and act through this application.",
      checks: checks, stress_tests: stress(D, s), verdict: v, next_actions: actions(D, s),
      resurvey_by: addMonths(on, D.verdicts[v.decision].resurvey_months) };
    if (opt.owner) r.app.owner = opt.owner;
    if (!r.app.industry) delete r.app.industry;
    if (opt.scan_refs && opt.scan_refs.length) r.scan_refs = opt.scan_refs;
    if (opt.override) { r.override = opt.override; }
    return r;
  }

  /* A verdict-card document summarizing a report; sha is the report file's SHA-256. */
  function card(D, r, sha, signedBy) {
    var dec = r.override ? r.override.decision : r.verdict.decision, w = {}, f = {}, st = { holds: 0, strains: 0, fails: 0, failing: [] }, s = {};
    D.checks.forEach(function (c) { s[c.id] = r.checks[c.id].score; (c.group === "wall" ? w : f)[c.id] = s[c.id]; });
    r.stress_tests.forEach(function (t) { st[t.result]++; if (t.result === "fails") st.failing.push(t.id); });
    var c = { spec: "load-bearing/verdict-card", version: D.version,
      app: { id: r.app.id, name: r.app.name, org: r.app.org, stack: r.app.stack, since: r.app.since },
      surveyed_on: r.surveyed_on, decision: dec, line: D.verdicts[dec].line, walls: w, fit_out: f, stress: st,
      top_actions: actions(D, s, 3), resurvey_by: r.resurvey_by, signed_by: signedBy || r.surveyors[0], report_sha256: sha };
    if (r.override) c.overridden = true;
    return c;
  }

  var LB = { verdict: verdict, stress: stress, actions: actions, report: report, card: card, addMonths: addMonths };
  if (typeof module !== "undefined" && module.exports) module.exports = LB;
  else root.LB = LB;
})(this);
