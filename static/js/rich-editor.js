// Small rich text editor: bold, italic, underline, lists and alignment. Output is cleaned to a safe whitelist.
(function () {
  var ATS = (window.ATS = window.ATS || {});
  var ALIGN = { left: 1, center: 1, right: 1, justify: 1 };

  function esc(s) { return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }
  function alignOf(el) {
    // read the raw style text: the page CSP does not apply inline styles inside parsed documents
    var m = /text-align\s*:\s*(left|center|right|justify|start)/i.exec(el.getAttribute("style") || "");
    var a = (el.getAttribute("align") || (m && m[1]) || "").toLowerCase();
    if (a === "start") a = "left";
    return ALIGN[a] ? a : "";
  }
  function walk(node, out) {
    node.childNodes.forEach(function (ch) {
      if (ch.nodeType === 3) { out.push(esc(ch.nodeValue)); return; }
      if (ch.nodeType !== 1) return;
      var t = ch.tagName.toLowerCase(), inner = [];
      walk(ch, inner);
      var h = inner.join(""), raw = ch.getAttribute("style") || "", a = alignOf(ch);
      var attr = a && a !== "left" ? ' align="' + a + '"' : "";
      if (t === "span" || t === "font") {
        if (/font-weight\s*:\s*(bold|[6-9]00)/i.test(raw)) h = "<b>" + h + "</b>";
        if (/font-style\s*:\s*italic/i.test(raw)) h = "<i>" + h + "</i>";
        if (/text-decoration[^;]*underline/i.test(raw)) h = "<u>" + h + "</u>";
        out.push(h);
      } else if (t === "b" || t === "strong") out.push("<b>" + h + "</b>");
      else if (t === "i" || t === "em") out.push("<i>" + h + "</i>");
      else if (t === "u") out.push("<u>" + h + "</u>");
      else if (t === "br") out.push("<br>");
      else if (t === "ul" || t === "ol") out.push("<" + t + ">" + (attr ? h.replace(/<li>/g, "<li" + attr + ">") : h) + "</" + t + ">");
      else if (t === "li") out.push("<li" + attr + ">" + h + "</li>");
      else if (t === "p" || t === "div") {
        if (/<(p|ul|ol)[ >]/.test(h)) out.push(attr ? h.replace(/<(li|p)>/g, "<$1" + attr + ">") : h);
        else out.push("<p" + attr + ">" + h + "</p>");
      }
      else out.push(h);
    });
  }
  function parse(html) { return new DOMParser().parseFromString("<body>" + (html || ""), "text/html").body; }

  ATS.plain = function (html) { return (parse(html).textContent || "").replace(/\u00a0/g, " ").trim(); };
  ATS.sanitize = function (html) {
    var out = [];
    walk(parse(String(html || "").slice(0, 12000)), out);
    var h = out.join("").replace(/(<br>|<p><\/p>|<p><br><\/p>)+$/g, "");
    return ATS.plain(h) ? h.slice(0, 8000) : "";
  };

  function area(root) { return root.querySelector(".rte-area"); }
  function normalize(a) {
    a.querySelectorAll("[style]").forEach(function (el) {
      var m = /text-align\s*:\s*(left|center|right|justify)/i.exec(el.getAttribute("style") || "");
      if (m && !el.getAttribute("align")) el.setAttribute("align", m[1].toLowerCase());
      el.removeAttribute("style");
    });
  }

  // Alignment without document.execCommand("justify*"): Chrome writes inline styles for it and our CSP blocks those.
  var ALIGN_CMD = { justifyLeft: "left", justifyCenter: "center", justifyRight: "right", justifyFull: "justify" };
  function wrapRootInline(a) {
    var run = [];
    function flush() {
      if (!run.length) return;
      var d = document.createElement("div");
      a.insertBefore(d, run[0]);
      run.forEach(function (n) { d.appendChild(n); });
      run = [];
    }
    Array.prototype.slice.call(a.childNodes).forEach(function (n) {
      if (n.nodeType === 1 && /^(DIV|P|UL|OL)$/.test(n.tagName)) flush();
      else if (n.nodeType === 3 && !n.nodeValue.trim() && !run.length) return;
      else run.push(n);
    });
    flush();
  }
  function setAlign(a, value) {
    var sel = window.getSelection(), r = sel.rangeCount ? sel.getRangeAt(0) : null;
    if (!r || !a.contains(r.commonAncestorContainer)) { r = document.createRange(); r.selectNodeContents(a); r.collapse(false); }
    var sc = r.startContainer, so = r.startOffset, ec = r.endContainer, eo = r.endOffset;
    var whole = sc === a || ec === a;
    if (!a.textContent.trim() && !a.querySelector("li")) {
      a.innerHTML = '<div><br></div>';
      r = document.createRange(); r.setStart(a.firstChild, 0); r.collapse(true);
      sc = ec = a.firstChild; so = eo = 0; whole = false;
    } else wrapRootInline(a);
    var blocks = [];
    a.querySelectorAll(":scope > div, :scope > p, :scope > ul > li, :scope > ol > li").forEach(function (b) {
      var probe = document.createRange(); probe.selectNodeContents(b);
      var after = r.compareBoundaryPoints(Range.END_TO_START, probe) > 0 ? false : true; // range starts before block end
      var before = r.compareBoundaryPoints(Range.START_TO_END, probe) < 0 ? false : true; // range ends after block start
      if (whole || (after && before)) blocks.push(b);
    });
    blocks.forEach(function (b) { if (value === "left") b.removeAttribute("align"); else b.setAttribute("align", value); });
    // restore the selection (moving nodes into wrappers collapses it)
    var nr = document.createRange();
    if (whole) { nr.selectNodeContents(a); }
    else { try { nr.setStart(sc, so); nr.setEnd(ec, eo); } catch (e) { nr.selectNodeContents(a); nr.collapse(false); } }
    sel.removeAllRanges(); sel.addRange(nr);
  }
  function count(root) {
    var n = ATS.plain(area(root).innerHTML).length, max = +root.dataset.max || 600;
    root.querySelector(".count").textContent = n + "/" + max;
    root.classList.toggle("over", n > max);
    var imp = root.querySelector("[data-ai-improve]");
    if (imp) imp.hidden = n === 0;
  }
  ATS.rte = {
    setValue: function (root, html) { area(root).innerHTML = html || ""; count(root); },
    getValue: function (root) { var a = area(root); normalize(a); return ATS.sanitize(a.innerHTML); },
    count: count
  };

  function refresh(root) {
    root.querySelectorAll(".rb[aria-pressed]").forEach(function (b) {
      var on = false;
      try { on = document.queryCommandState(b.dataset.cmd); } catch (e) {}
      b.setAttribute("aria-pressed", String(on));
    });
  }
  ["pointerdown", "mousedown"].forEach(function (ev) {
    document.addEventListener(ev, function (e) { if (e.target.closest(".rte-bar .rb")) e.preventDefault(); });
  });
  document.addEventListener("click", function (e) {
    var b = e.target.closest(".rte-bar .rb");
    if (!b) return;
    var root = b.closest(".rte"), a = area(root);
    a.focus();
    if (ALIGN_CMD[b.dataset.cmd]) setAlign(a, ALIGN_CMD[b.dataset.cmd]);
    else {
      document.execCommand("styleWithCSS", false, false); // write <b>, <i>, <u>, not style="..."
      document.execCommand(b.dataset.cmd, false, null);
    }
    normalize(a);
    a.dispatchEvent(new Event("input", { bubbles: true }));
    refresh(root);
  });
  document.addEventListener("paste", function (e) {
    if (!e.target.closest || !e.target.closest(".rte-area")) return;
    e.preventDefault();
    var text = (e.clipboardData || window.clipboardData).getData("text/plain");
    document.execCommand("insertText", false, text);
  });
  document.addEventListener("selectionchange", function () {
    var sel = window.getSelection();
    var node = sel && sel.anchorNode && (sel.anchorNode.nodeType === 1 ? sel.anchorNode : sel.anchorNode.parentElement);
    var root = node && node.closest && node.closest(".rte");
    if (root) refresh(root);
  });
})();
