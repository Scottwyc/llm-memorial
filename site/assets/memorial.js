/* AI LLM 纪念馆 前端运行时
   零依赖，零构建，零外部请求。数据只来自同仓库的 data/site.json。
   取不到数据时必须在页面上留下可读的诊断，绝不允许白屏。 */

(function (global) {
  "use strict";

  var DATA_CANDIDATES = ["data/site.json", "../data/site.json", "./data/site.json"];

  var site = null;
  var loaded = null;

  /* ---------- 小工具 ---------- */

  function esc(s) {
    if (s === null || s === undefined) return "";
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== null && text !== undefined) node.textContent = String(text);
    return node;
  }

  function qs(name, fallback) {
    var v = new URLSearchParams(location.search).get(name);
    return v === null || v === "" ? fallback : v;
  }

  function day(iso) {
    if (!iso) return null;
    return String(iso).slice(0, 10);
  }

  /* 取不到的元数据一律显式留白，不猜、不补、不插值 */
  function dash(v, label) {
    if (v === null || v === undefined || v === "") {
      return '<span class="null">' + esc(label || "未核实") + "</span>";
    }
    return esc(v);
  }

  function num(v, digits) {
    if (v === null || v === undefined) return '<span class="null">未测</span>';
    return esc(typeof v === "number" ? v.toFixed(digits === undefined ? 3 : digits) : v);
  }

  /* ---------- 数据加载 ---------- */

  function load() {
    if (loaded) return loaded;
    var tried = [];
    loaded = (function step(i) {
      if (i >= DATA_CANDIDATES.length) {
        var e = new Error("全部候选路径都取不到数据");
        e.tried = tried;
        throw e;
      }
      var path = DATA_CANDIDATES[i];
      return fetch(path, { cache: "no-store" })
        .then(function (res) {
          if (!res.ok) {
            tried.push(path + "  →  HTTP " + res.status + " " + (res.statusText || ""));
            return step(i + 1);
          }
          return res
            .json()
            .then(function (json) {
              if (!json || !json.meta || !Array.isArray(json.answers)) {
                tried.push(path + "  →  取到了但不是约定的结构（缺 meta 或 answers）");
                return step(i + 1);
              }
              site = json;
              site.__path = path;
              return json;
            })
            .catch(function (err) {
              tried.push(path + "  →  JSON 解析失败 " + err.message);
              return step(i + 1);
            });
        })
        .catch(function (err) {
          tried.push(path + "  →  " + (err && err.message ? err.message : err));
          return step(i + 1);
        });
    })(0);
    return loaded;
  }

  /* ---------- 诊断块 ---------- */

  function renderDiag(host, err) {
    host.innerHTML = "";
    var box = el("div", "diag");
    box.innerHTML =
      '<div class="kicker">取不到馆藏数据</div>' +
      "<h2>页面没有崩，是数据没读到</h2>" +
      "<p>本站纯静态，页面结构靠同目录的 <code>data/site.json</code>。" +
      "浏览器对 <code>file://</code> 的 fetch 有限制，直接双击 html 一定会走到这个分支。" +
      "请起一个本地服务再访问。</p>" +
      "<pre>python -m http.server 8000</pre>" +
      "<p>依次试过这些路径：</p>" +
      "<pre>" +
      esc((err && err.tried && err.tried.length ? err.tried : [String(err)]).join("\n")) +
      "</pre>" +
      "<p>如果这是线上地址报的错，说明这一版部署里没有带上数据文件，" +
      "属于部署问题，不是浏览器问题。</p>";
    host.appendChild(box);
  }

  /* ---------- 骨架 ---------- */

  var NAV = [
    ["index.html", "大厅", "index"],
    ["axis.html", "主题轴", "axis"],
    ["compare.html", "同题对照", "compare"],
    ["search.html", "检索", "search"],
    ["exhibit.html", "展品", "exhibit"],
    ["room.html", "展间", "room"],
    ["protocol.html", "采集规范", "protocol"],
  ];

  function chrome(active) {
    var head = document.getElementById("masthead");
    if (head) {
      head.className = "masthead";
      head.innerHTML =
        '<div class="wrap"><div class="masthead__row">' +
        '<a class="brand" href="index.html">' +
        '<span class="brand__zh">大模型纪念馆</span>' +
        '<span class="brand__en">LLM Memorial</span></a>' +
        '<nav class="top">' +
        NAV.map(function (n) {
          var cur = n[2] === active ? ' aria-current="page"' : "";
          return '<a href="' + n[0] + '"' + cur + ">" + esc(n[1]) + "</a>";
        }).join("") +
        "</nav></div></div>";
    }

    var foot = document.getElementById("colophon");
    if (foot) {
      foot.className = "colophon";
      var m = site ? site.meta : null;
      foot.innerHTML =
        '<div class="wrap"><div class="colophon__grid">' +
        "<div>大模型纪念馆<br>LLM Memorial<br>" +
        '<a href="https://github.com/Scottwyc/llm-memorial">github.com/Scottwyc/llm-memorial</a></div>' +
        "<div>代码 AGPL-3.0<br>题库 CC BY-SA 4.0<br>回答与快照 CC BY 4.0<br>策展文案与视觉 CC BY-NC-SA 4.0<br>本仓库不含任何模型权重</div>" +
        "<div>数据集 " + (m ? esc(m.dataset_version) : "—") +
        "<br>题库 " + (m ? esc(m.promptset_version) : "—") +
        "<br>生成于 " + (m ? esc(m.generated_at) : "—") +
        "<br>数据源 " + (site ? esc(site.__path) : "—") + "</div>" +
        "</div></div>";
    }
  }

  /* ---------- 进场动效 ---------- */

  function reveal(root) {
    var items = Array.prototype.slice.call(
      (root || document).querySelectorAll(".reveal, .plaque"));
    // Anything already on screen is shown synchronously. Relying on the
    // observer alone means a page whose observer never fires is a blank page,
    // which is indistinguishable from a broken build.
    var below = [];
    var above = [];
    items.forEach(function (n) {
      if (n.getBoundingClientRect().top < (global.innerHeight || 800)) {
        above.push(n);
      } else {
        below.push(n);
      }
    });
    // Next frame, not the same one, so the transition still plays.
    global.requestAnimationFrame(function () {
      above.forEach(function (n) {
        n.classList.add("in");
      });
    });
    if (!("IntersectionObserver" in global) || !below.length) return;
    var io = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (en) {
          if (en.isIntersecting) {
            en.target.classList.add("in");
            io.unobserve(en.target);
          }
        });
      },
      { rootMargin: "0px 0px -8% 0px", threshold: 0.05 }
    );
    below.forEach(function (n) {
      io.observe(n);
    });
  }

  /* ---------- 领域查询 ---------- */

  function exhibit(id) {
    if (!site) return null;
    for (var i = 0; i < site.exhibits.length; i++) {
      if (site.exhibits[i].exhibit_id === id) return site.exhibits[i];
    }
    return null;
  }

  function prompt(id) {
    if (!site) return null;
    for (var i = 0; i < site.prompts.length; i++) {
      if (site.prompts[i].prompt_id === id) return site.prompts[i];
    }
    return null;
  }

  function axisName(axis) {
    if (!site) return axis;
    for (var i = 0; i < site.axes.length; i++) {
      if (site.axes[i].axis === axis) return site.axes[i].name_zh;
    }
    return axis;
  }

  function exhibitName(id) {
    var e = exhibit(id);
    return e ? e.display_name : id;
  }

  function promptsIn(axis) {
    return site.prompts.filter(function (p) {
      return p.axis === axis;
    });
  }

  function answersFor(exhibitId, promptId) {
    return site.answers.filter(function (a) {
      return a.exhibit_id === exhibitId && (!promptId || a.prompt_id === promptId);
    });
  }

  function coverageOf(promptId) {
    return (site.coverage && site.coverage[promptId]) || {};
  }

  function divergenceOf(promptId, exhibitId) {
    var g = site.divergence && site.divergence[promptId];
    return g ? g[exhibitId] : null;
  }

  /* ---------- 公共片段 ---------- */

  function statusBadge(ex) {
    if (ex.status === "live") return '<span class="badge badge--live">在展</span>';
    return '<span class="badge badge--down">无法展出</span>';
  }

  function reproBadge(ex) {
    if (ex.reproducible) return '<span class="badge">可复现</span>';
    return '<span class="badge badge--null">不可复现</span>';
  }

  var markdown = typeof window.markdownit === "function"
    ? window.markdownit({ html: false, linkify: false, breaks: false }) : null;
  if (markdown) {
    markdown.disable(["image", "link", "autolink"]);
  }

  function answerCard(a, showExhibit) {
    var card = el("article", "answer reveal");
    var bar = el("div", "answer__bar");
    bar.innerHTML =
      '<span class="answer__n">第 ' + a.sample_index + " 次</span>" +
      (showExhibit ? "<span>" + esc(exhibitName(a.exhibit_id)) + "</span>" : "") +
      "<span>" + esc(a.prompt_id) + "</span>" +
      "<span>" + esc(a.finish_reason === "length" ? "截断于 max_tokens" : a.finish_reason || "无结束原因") + "</span>" +
      "<span>" + esc(a.token_count === null || a.token_count === undefined ? "无 token 数" : a.token_count + " token") + "</span>" +
      (a.echo_matches_declared === false ? '<span class="badge badge--red">回显不符</span>' : "");
    card.appendChild(bar);

    var body = el("div", "answer__body answer__body--rendered");
    var original = a.text || "";
    function render(raw) {
      body.classList.toggle("answer__body--rendered", !raw && !!markdown);
      if (raw || !markdown) body.textContent = original;
      else body.innerHTML = markdown.render(original);
    }
    render(false);
    card.appendChild(body);
    if (markdown) {
      var view = el("button", "answer__view", "查看原文");
      view.type = "button";
      view.setAttribute("aria-pressed", "false");
      view.addEventListener("click", function () {
        var raw = view.getAttribute("aria-pressed") !== "true";
        view.setAttribute("aria-pressed", String(raw));
        view.textContent = raw ? "查看排版" : "查看原文";
        render(raw);
      });
      card.appendChild(view);
    }

    var long = (a.text || "").length > 620 || (a.text || "").split("\n").length > 9;
    if (long) {
      var btn = el("button", "answer__more", "展开全文");
      btn.type = "button";
      btn.addEventListener("click", function () {
        var open = card.classList.toggle("open");
        btn.textContent = open ? "收起" : "展开全文";
      });
      card.appendChild(btn);
    }
    return card;
  }

  function emptyHall(label) {
    return (
      '<div class="matrix__cell matrix__cell--void">' + esc(label || "此处无馆藏") + "</div>"
    );
  }

  /* ---------- 启动 ---------- */

  function boot(opts) {
    var app = document.getElementById("app");
    if (!app) return;
    load()
      .then(function () {
        chrome(opts.active);
        document.title = opts.docTitle ? opts.docTitle() : document.title;
        app.innerHTML = "";
        opts.render(app);
        reveal(app);
        document.documentElement.classList.add("ready");
      })
      .catch(function (err) {
        chrome(opts.active);
        app.innerHTML = "";
        renderDiag(app, err);
        if (global.console) global.console.error("[memorial] data load failed", err);
      });
  }

  global.M = {
    boot: boot,
    load: load,
    esc: esc,
    el: el,
    qs: qs,
    day: day,
    dash: dash,
    num: num,
    reveal: reveal,
    exhibit: exhibit,
    prompt: prompt,
    axisName: axisName,
    exhibitName: exhibitName,
    promptsIn: promptsIn,
    answersFor: answersFor,
    coverageOf: coverageOf,
    divergenceOf: divergenceOf,
    statusBadge: statusBadge,
    reproBadge: reproBadge,
    answerCard: answerCard,
    emptyHall: emptyHall,
    get site() {
      return site;
    },
  };
})(window);
