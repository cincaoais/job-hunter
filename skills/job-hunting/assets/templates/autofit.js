(function () {
  "use strict";
  if (window.__resumeAutofit) return;
  window.__resumeAutofit = true;
  var root = document.documentElement, body = document.body;
  var gap0 = root.style.getPropertyValue("--gap"), lh0 = body.style.lineHeight;
  var probe = document.createElement("div");
  probe.style.cssText = "position:absolute;left:-9999px;top:0;width:1mm;height:1mm;visibility:hidden";
  body.appendChild(probe);
  var pxPerMm = probe.getBoundingClientRect().height; probe.parentNode.removeChild(probe);
  var toMm = function (v, d) { var n = parseFloat(v); return isNaN(n) ? d : /px$/i.test(v.trim()) ? n / pxPerMm : n; };
  var m = null, page = null, firstTop = null;
  for (var i = 0; i < document.styleSheets.length; i++) {
    var rules = document.styleSheets[i].cssRules || [];
    for (var j = 0; j < rules.length; j++) if (rules[j].type === 6) {
      if (rules[j].selectorText) firstTop = rules[j].style.getPropertyValue("margin-top");
      else page = rules[j].style;
    }
  }
  if (page && page.getPropertyValue("margin")) {
    var mv = page.getPropertyValue("margin").trim().split(/\s+/);
    m = [mv[0], mv[1] || mv[0], mv[2] || mv[0], mv[3] || mv[1] || mv[0]].map(function (v) { return toMm(v, 0); });
  }
  var firstH = m ? (297 - (firstTop ? toMm(firstTop, m[0]) : m[0]) - m[2]) * pxPerMm : 0;
  var laterH = m ? (297 - m[0] - m[2]) * pxPerMm : 0, contentW = m ? 210 - m[1] - m[3] : 0;
  var reset = function () { root.style.setProperty("--gap", gap0); body.style.lineHeight = lh0; };
  var fit = function () {
    if (!laterH) return;
    reset();
    body.style.width = contentW + "mm";
    var cs = getComputedStyle(root), bs = getComputedStyle(body);
    var gapRaw = cs.getPropertyValue("--gap").trim(), gap = parseFloat(gapRaw) || 0;
    var unit = (gapRaw.match(/[a-z%]+/i) || ["pt"])[0];
    var ratio = parseFloat(bs.lineHeight) / parseFloat(bs.fontSize) || 1.45;
    var apply = function (k) {
      root.style.setProperty("--gap", (gap * k).toFixed(3) + unit);
      body.style.lineHeight = Math.max(1.25, ratio * k).toFixed(3);
    };
    var height = function () { return body.getBoundingClientRect().height; };
    var pages = function (h) { return h <= firstH ? 1 : 1 + Math.ceil((h - firstH) / laterH - 0.002); };
    var fill = function (h) { var p = pages(h); return p === 1 ? h / firstH : (h - firstH - (p - 2) * laterH) / laterH; };
    var h1 = height(), base = pages(h1), k = 1;
    if (base > 1 && fill(h1) <= 0.25) {
      apply(0.85);
      if (pages(height()) < base) {
        var lo = 0.85, hi = 1;
        for (var n = 0; n < 24; n++) {
          var mid = (lo + hi) / 2;
          apply(mid);
          if (pages(height()) < base) lo = mid; else hi = mid;
        }
        k = lo;
      }
      apply(k);
    }
    if (k === 1) reset();
    root.setAttribute("data-autofit", "k=" + k.toFixed(3));
    body.style.width = "";
  };
  root.setAttribute("data-autofit", "k=1.000");
  window.addEventListener("beforeprint", fit);
})();
