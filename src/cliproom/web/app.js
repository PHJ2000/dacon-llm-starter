"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const paths = {
    help: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20Z M9 9a3 3 0 1 1 4.5 2.6Q12 12.4 12 14 M12 17h.01",
    x: "M6 6l12 12M6 18 18 6",
    plus: "M12 4v16M4 12h16",
    save: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
    open: "M4 19 7 10h15l-3 9H4a2 2 0 0 1-2-2V5h8l3 2h6",
    swap: "M4 7h16l-4-4M20 17H4l4 4",
    search: "M17 10A7 7 0 1 1 3 10a7 7 0 1 1 14 0Zm-2 5 6 6",
    next: "m9 5 7 7-7 7",
    prev: "m15 5-7 7 7 7",
    done: "m4 12 5 5L20 6",
    external: "M5 19 18 6M7 6h11v11",
    page: "M5 3h10l5 5v13H5ZM14 3v6h6M9 13h7M9 17h4",
    refresh: "M20 10a8 8 0 1 0 0 5M20 4v6h-6",
    list: "M4 6h2m4 0h10M4 12h2m4 0h10M4 18h2m4 0h10",
  };
  const icon = (id) =>
    `<svg viewBox="0 0 24 24" class="ico" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round" stroke-linecap="round"><path d="${paths[id]}"/></svg>`;
  document
    .querySelectorAll("[data-icon]")
    .forEach((el) => (el.outerHTML = icon(el.dataset.icon)));
  const esc = (s) =>
    String(s ?? "").replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
  const num = (n) => n.toLocaleString("ko-KR");
  const pct = (v) => (v == null ? "—" : (v * 100).toFixed(1) + "%");
  const choice = (k, name, on = false) =>
    `<option value="${esc(k)}"${on ? " selected" : ""}>${esc(name)}</option>`;
  const ratio = (a, b) => (b ? a / b : null);
  const fmt = (v) => (v === null ? "판정 불가" : v === 1 ? "관련" : "제외");
  const badge = (v, known = false) =>
    `<span class="pill ${v === 1 ? "yes" : v === 0 ? "no" : "na"}">${v === null && known ? "미입력" : fmt(v)}</span>`;
  const synthetic = $("initial").textContent;
  const offline = !!synthetic;
  const modal = $("dialog");
  const LIMIT = 5000;
  const state = {
    data: null,
    a: 0,
    b: 1,
    scope: "all",
    page: 1,
    marks: new Map(),
    dirty: false,
    active: null,
    editing: false,
  };
  const ok = (
    test,
    reason = "클립룸 1.0의 결과 또는 검수 백업 JSON을 확인하세요.",
  ) => {
    if (!test) throw new Error(reason);
  };
  function stats(records, answers) {
    const out = {
      rows: records.length,
      labeled: 0,
      positive: 0,
      invalid: 0,
      tp: 0,
      fp: 0,
      fn: 0,
      tn: 0,
      invalid_neg: 0,
      invalid_pos: 0,
    };
    records.forEach(({ label }, i) => {
      const x = answers[i].value;
      if (x === 1) out.positive++;
      if (x === null) out.invalid++;
      if (label === null) return;
      out.labeled++;
      const key =
        x === null
          ? label
            ? "invalid_pos"
            : "invalid_neg"
          : label
            ? x
              ? "tp"
              : "fn"
            : x
              ? "fp"
              : "tn";
      out[key]++;
    });
    const { tp, tn, fp, fn, invalid_pos: miss, labeled, rows, invalid } = out;
    return {
      ...out,
      unlabeled: rows - labeled,
      accuracy: ratio(tp + tn, labeled),
      precision: ratio(tp, tp + fp),
      recall: ratio(tp, tp + fn + miss),
      f1: ratio(2 * tp, 2 * tp + fp + fn + miss),
      coverage: ratio(rows - invalid, rows),
    };
  }
  const str = (v, n) =>
    typeof v === "string" && v.length <= n * 2 && Array.from(v).length <= n;
  const binary = (v) => v === null || v === 1 || v === 0;
  async function verified(source) {
    const wrapped = source?.schema === "cliproom-review/1";
    const d = wrapped ? source.result : source;
    ok(
      d?.schema === "cliproom/1" &&
        /^[a-f0-9]{64}$/.test(d.dataset) &&
        str(d.dataset, 64),
    );
    ok(
      Array.isArray(d.labels) &&
        d.labels.length === 2 &&
        d.labels.every((t) => str(t, 24) && t.trim()) &&
        d.labels[0] !== d.labels[1],
    );
    ok(
      Array.isArray(d.records) &&
        d.records.length > 0 &&
        d.records.length <= LIMIT &&
        typeof d.text === "boolean",
    );
    const ids = new Set();
    const records = d.records.map(({ title, content, id, row, label }) => {
      ok(
        str(title, 600) &&
          str(content, 12000) &&
          str(id, 96) &&
          id.trim() &&
          !ids.has(id) &&
          binary(label),
      );
      ok(
        Number.isInteger(row) &&
          row >= 2 &&
          row <= LIMIT + 1 &&
          (d.text || (!title && !content)),
      );
      ids.add(id);
      return { content, id, label, row, title };
    });
    if (d.text && globalThis.crypto?.subtle) {
      const h = await crypto.subtle.digest(
        "SHA-256",
        new TextEncoder().encode(JSON.stringify(records)),
      );
      ok(
        Array.from(new Uint8Array(h), (v) =>
          v.toString(16).padStart(2, "0"),
        ).join("") === d.dataset,
        "원문과 자료 식별값이 다릅니다. 손상되지 않은 결과 파일을 선택하세요.",
      );
    }
    ok(
      Array.isArray(d.methods) &&
        d.methods.length >= 2 &&
        d.methods.length <= 8,
    );
    const methods = d.methods.map(({ kind, name, answers, options }) => {
      ok(
        ["column", "wide", "focus", "openai"].includes(kind) &&
          str(name, 180) &&
          name.trim(),
      );
      ok(
        Array.isArray(answers) &&
          answers.length === records.length &&
          options &&
          typeof options === "object" &&
          !Array.isArray(options) &&
          JSON.stringify(options).length <= 4096,
      );
      const clean = answers.map(({ value, reason, hits }) => {
        ok(
          binary(value) &&
            str(reason, 160) &&
            Array.isArray(hits) &&
            hits.length <= 3 &&
            hits.every((v) => str(v, 60)),
        );
        return { value, reason, hits };
      });
      return {
        name,
        kind,
        answers: clean,
        options,
        metrics: stats(records, clean),
      };
    });
    const marks = new Map();
    let a = 0,
      b = 1;
    if (wrapped) {
      ok(
        Array.isArray(source.reviews) &&
          source.reviews.length <= records.length,
      );
      for (const { id, action, note } of source.reviews) {
        ok(
          ids.has(id) &&
            !marks.has(id) &&
            ["yes", "no", "hold"].includes(action) &&
            str(note, 500),
        );
        marks.set(id, { action, note });
      }
      a = source.a;
      b = source.b;
      ok(
        Number.isInteger(a) &&
          Number.isInteger(b) &&
          methods[a] &&
          methods[b] &&
          a !== b,
      );
    }
    const skipped =
      Number.isInteger(d.skipped) && d.skipped >= 0 && d.skipped <= LIMIT
        ? d.skipped
        : 0;
    return {
      data: {
        schema: "cliproom/1",
        text: d.text,
        dataset: d.dataset,
        records,
        labels: d.labels,
        methods,
        skipped,
        demo: d.demo === true,
      },
      a,
      b,
      marks,
    };
  }
  const getMethods = () => [
    state.data.methods[state.a],
    state.data.methods[state.b],
  ];
  function line(i) {
    const [A, B] = getMethods(),
      r = state.data.records[i],
      x = A.answers[i],
      y = B.answers[i],
      t = r.label;
    const error = t !== null && x.value !== t;
    const changed = x.value !== y.value;
    const cell =
      t === null
        ? "unlabeled"
        : t
          ? x.value === null
            ? "invalid_pos"
            : x.value
              ? "tp"
              : "fn"
          : x.value === null
            ? "invalid_neg"
            : x.value
              ? "fp"
              : "tn";
    return {
      i,
      r,
      x,
      y,
      cell,
      mark: state.marks.get(r.id),
      error,
      changed,
      better: changed && t !== null && x.value === t,
      worse: changed && t !== null && y.value === t,
    };
  }
  const picks = {
    all: ["전체", () => true],
    wrong: ["오분류", (l) => l.error],
    diff: ["판정 차이", (l) => l.changed],
    todo: ["미검수", (l) => !l.mark],
    saved: ["검수함", (l) => !!l.mark],
    accepted: ["검수 · 관련", (l) => l.mark?.action === "yes"],
    removed: ["검수 · 제외", (l) => l.mark?.action === "no"],
    hold: ["보류", (l) => l.mark?.action === "hold"],
    improved: ["개선", (l) => l.better],
    regressed: ["악화", (l) => l.worse],
    invalid: ["판정 불가", (l) => l.x.value === null],
    keep: ["A 관련", (l) => l.x.value === 1],
    drop: ["A 제외", (l) => l.x.value === 0],
    tp: ["관련 적중", (l) => l.cell === "tp"],
    tn: ["제외 적중", (l) => l.cell === "tn"],
    fp: ["잘못 포함", (l) => l.cell === "fp"],
    fn: ["관련 누락", (l) => l.cell === "fn"],
    invalid_pos: ["관련 · 판정 불가", (l) => l.cell === "invalid_pos"],
    invalid_neg: ["제외 · 판정 불가", (l) => l.cell === "invalid_neg"],
    unlabeled: ["정답 미입력", (l) => l.cell === "unlabeled"],
  };
  const quick = ["all", "wrong", "diff", "todo"];
  const actionText = { yes: "관련", no: "제외", hold: "보류" };
  function count(scope) {
    return state.lines.reduce((n, l) => n + Number(picks[scope][1](l)), 0);
  }
  function selectRows() {
    const phrase = $("search").value.trim().toLocaleLowerCase("ko-KR");
    return state.lines.filter(
      (l) =>
        picks[state.scope][1](l) &&
        (!phrase ||
          [l.r.title, l.r.content, l.r.id, l.mark?.note].some((s) =>
            s?.toLocaleLowerCase("ko-KR").includes(phrase),
          )),
    );
  }
  function toast(msg) {
    $("toast").hidden = false;
    $("toast").textContent = msg;
    clearTimeout(state.timer);
    state.timer = setTimeout(() => ($("toast").hidden = true), 3500);
  }
  function fail(msg) {
    const node = modal.open ? $("dialog-error") : $("error");
    node.textContent = msg;
    node.hidden = false;
    if (modal.open) node.scrollIntoView({ block: "nearest" });
  }
  function show(title, body, kind = "") {
    $("dialog-title").textContent = title;
    $("dialog-error").hidden = true;
    $("sheet").innerHTML = body;
    modal.className = kind;
    if (!modal.open) modal.showModal();
    $("dialog-title").focus({ preventScroll: true });
    modal.scrollTop = 0;
  }
  function dismiss() {
    if (
      state.editing &&
      !confirm("입력 중인 검수 내용을 저장하지 않고 닫을까요?")
    )
      return;
    state.editing = false;
    modal.close();
  }
  $("close").onclick = dismiss;
  modal.addEventListener("cancel", (e) => {
    e.preventDefault();
    dismiss();
  });
  window.addEventListener("beforeunload", (e) => {
    if (state.dirty || state.editing) {
      e.preventDefault();
      e.returnValue = "";
    }
  });
  function start(batch) {
    Object.assign(state, batch, {
      dirty: false,
      editing: false,
      scope: "all",
      page: 1,
    });
    $("search").value = "";
    $("error").hidden = true;
    $("export").disabled = false;
    $("workbench").hidden = false;
    $("local").textContent = offline ? "오프라인 보고서" : "로컬 분석";
    if (modal.open) modal.close();
    render();
    window.scrollTo({ top: 0, behavior: "instant" });
  }
  function render() {
    const { data: d, a, b } = state;
    state.lines = d.records.map((_, i) => line(i));
    $("source-info").innerHTML =
      `<span class="stamp-type">${d.demo ? "가상 기사" : offline ? "결과 보고서" : "내 자료"}</span> ${num(d.records.length)}건 <i></i> <span>정답 ${num(d.methods[a].metrics.labeled)}건</span>${d.skipped ? " <i></i> 빈 행 " + num(d.skipped) + "개 제외" : ""}`;
    $("privacy").textContent =
      (d.demo ? "연습용 가상 기사입니다. 실제 성능과 다를 수 있습니다. " : "") +
      (d.text
        ? "검수하는 동안 원문이 브라우저 메모리에 남습니다. "
        : "원문을 제외한 결과입니다. ") +
      "검수 내역은 결과 저장에서 백업하세요.";
    for (const side of ["a", "b"]) {
      const sel = $("method-" + side);
      sel.innerHTML = d.methods
        .map((m, i) =>
          choice(
            i,
            m.name +
              (d.methods.some((o, j) => i !== j && o.name === m.name)
                ? " · " + (i + 1)
                : ""),
            state[side] === i,
          ),
        )
        .join("");
      sel.onchange = () => {
        const next = Number(sel.value),
          other = side === "a" ? "b" : "a";
        if (next === state[other]) state[other] = state[side];
        state[side] = next;
        state.page = 1;
        render();
      };
    }
    $("swap").onclick = () => {
      state.a = b;
      state.b = a;
      state.page = 1;
      render();
    };
    renderOverview();
    renderQueue();
  }

  function renderOverview() {
    const [A, B] = getMethods(),
      s = A.metrics,
      t = B.metrics;
    const cards = s.labeled
      ? [
          ["accuracy", "정확도"],
          ["f1", "F1 점수"],
          ["precision", "정밀도"],
          ["recall", "재현율"],
        ]
      : [
          ["positive", "관련 판정"],
          ["negative", "제외 판정"],
          ["coverage", "판정률"],
          ["invalid", "판정 불가"],
        ];
    const show = (m, k) =>
      k === "negative"
        ? num(m.rows - m.positive - m.invalid)
        : ["positive", "invalid"].includes(k)
          ? num(m[k])
          : pct(m[k]);
    const score = cards
      .map(([key, title]) => {
        const x = key === "negative" ? s.rows - s.positive - s.invalid : s[key],
          y = key === "negative" ? t.rows - t.positive - t.invalid : t[key];
        const isRate = !["negative", "positive", "invalid"].includes(key);
        const d = x == null || y == null ? null : x - y;
        const delta =
          d === null
            ? "비교 불가"
            : d === 0
              ? "같음"
              : (d > 0 ? "+" : "−") +
                (isRate
                  ? (Math.abs(d) * 100).toFixed(1) + "%p"
                  : num(Math.abs(d)) + "건");
        return `<div class="measure">
     <span class="m-label">${title}</span>
     <strong>${show(s, key)}</strong>
     <span class="subscore"><span>B</span> ${show(t, key)}</span>
     <span class="delta ${isRate && d ? (d > 0 ? "gain" : "loss") : ""}">${delta}</span>
   </div>`;
      })
      .join("");
    const chip = (id, title) =>
      `<button class="change ${id}" data-pick="${id}">${title} <b>${num(count(id))}건</b> ${icon("next")}</button>`;
    $("metrics").innerHTML = `<div class="score-grid">${score}</div>
 <div class="change-row"><span>${s.labeled ? "B에서 A로 전환하면" : "정답 없는 자료"}</span>
 ${s.labeled ? chip("improved", "개선") + chip("regressed", "악화") : chip("diff", "판정 차이") + chip("invalid", "판정 불가")}</div>`;
    $("scored").textContent = s.labeled
      ? "정답 " + num(s.labeled) + "건 기준"
      : "전체 " + num(s.rows) + "건 기준";
    const cell = (id, type, n = s[id]) =>
      `<button data-pick="${id}" class="matrix-cell ${type}" aria-label="${picks[id][0]} ${n}건" ${!n ? "disabled" : ""}>${num(n)}</button>`;
    $("matrix").innerHTML = s.labeled
      ? `<div class="matrix-grid">
 <span class="corner">정답 / 판정</span><span>관련</span><span>제외</span><span>불가</span>
 <span>관련</span>${cell("tp", "hit")}${cell("fn", "miss")}${cell("invalid_pos", "absent")}
 <span>제외</span>${cell("fp", "miss")}${cell("tn", "hit")}${cell("invalid_neg", "absent")}</div>
 <div class="legend"><span>적중</span><span>오분류</span><span>판정 불가</span></div>`
      : `<div class="matrix-grid loose"><span>관련</span><span>제외</span><span>판정 불가</span>${cell("keep", "hit", s.positive)}${cell("drop", "absent", s.rows - s.invalid - s.positive)}${cell("invalid", "miss", s.invalid)}</div><p class="hint">정답 열을 연결하면 성능도 확인할 수 있습니다.</p>`;
  }
  const perPage = 10;
  function renderQueue() {
    const n = state.data.records.length,
      done = state.marks.size;
    const selected = selectRows(),
      len = selected.length;
    const pages = Math.max(1, Math.ceil(len / perPage));
    state.page = Math.max(1, Math.min(state.page, pages));
    const first = (state.page - 1) * perPage;
    $("review-count").textContent = `검수 ${num(done)} / ${num(n)}`;
    $("progress").max = n;
    $("progress").value = done;
    $("counter").textContent = num(len);
    $("filters").innerHTML = quick
      .map(
        (k) =>
          `<button aria-pressed="${state.scope === k}" data-pick="${k}">${picks[k][0]} <span>${num(count(k))}</span></button>`,
      )
      .join("");
    $("scope").innerHTML = Object.keys(picks)
      .map((k) =>
        choice(k, picks[k][0] + " · " + num(count(k)), state.scope === k),
      )
      .join("");
    const rows = selected
      .slice(first, first + perPage)
      .map(({ i, r, x, y, error, changed, mark }) => {
        const title = r.title || r.content.slice(0, 100) || "기사 " + r.id;
        return `<tr><td class="id">${esc(r.id)}</td><td class="article-name">
     <button data-article="${i}">${esc(title)}</button>
     <small>${esc(x.reason)}${changed ? "<b>판정 차이</b>" : ""}</small></td>
     <td data-col="정답">${badge(r.label, true)}</td>
     <td data-col="A" class="${error ? "error" : ""}">${badge(x.value)}</td>
     <td data-col="B">${badge(y.value)}</td>
     <td class="review-state">${mark ? icon("done") + actionText[mark.action] : "미검수"}</td>
     <td class="arrow">${icon("next")}</td></tr>`;
      })
      .join("");
    $("rows").innerHTML = len
      ? `<table>
 <caption class="sr">기사별 정답, 두 방식의 판정과 검수 상태</caption>
 <thead><tr><th scope="col">번호</th><th scope="col">기사</th><th scope="col">정답</th><th scope="col">A 판정</th><th scope="col">B 판정</th><th scope="col">검수</th><th scope="col" aria-label="자세히"></th></tr></thead>
 <tbody>${rows}</tbody></table>`
      : `<div class="empty"><b>일치하는 기사가 없습니다.</b><button data-pick="all">${icon("refresh")}전체 목록 보기</button></div>`;
    $("pager").innerHTML = len
      ? `<span>${num(first + 1)}–${num(Math.min(len, first + perPage))} / ${num(len)}건</span><div>
 <button data-page="-1" aria-label="이전 페이지" ${state.page === 1 ? "disabled" : ""}>${icon("prev")}</button>
 <span>${state.page} / ${pages}</span>
 <button data-page="1" aria-label="다음 페이지" ${state.page === pages ? "disabled" : ""}>${icon("next")}</button></div>`
      : "";
    $("announce").textContent =
      `${picks[state.scope][0]} ${num(len)}건 · ${state.page}페이지`;
  }
  function focusQueue() {
    $("queue-title").focus({ preventScroll: true });
    $("queue").scrollIntoView({ block: "start" });
  }
  function pick(k, clear) {
    state.scope = k;
    state.page = 1;
    if (clear) $("search").value = "";
    renderQueue();
  }
  $("workbench").addEventListener("click", (e) => {
    const el = e.target.closest("button");
    if (el?.dataset.pick) {
      const fromChart = !!el.closest("#overview");
      pick(el.dataset.pick, fromChart || !!el.closest(".empty"));
      if (fromChart) focusQueue();
      else
        $("filters")
          .querySelector("[aria-pressed=true]")
          ?.focus({ preventScroll: true });
    } else if (el?.dataset.page) {
      state.page += Number(el.dataset.page);
      renderQueue();
      focusQueue();
    } else if (
      e.target.closest("#rows tr") &&
      !window.getSelection()?.toString()
    ) {
      const btn = e.target.closest("tr").querySelector("[data-article]");
      if (btn) {
        btn.focus({ preventScroll: true });
        detail(Number(btn.dataset.article));
      }
    }
  });
  $("search").oninput = () => {
    state.page = 1;
    renderQueue();
  };
  $("scope").onchange = (e) => pick(e.currentTarget.value, false);
  function marked(text, hits) {
    // 규칙과 일치한 원문만 강조한다. 불러온 결과의 문자열을 정규식으로 실행하지 않는다.
    const phrases = Array.from(new Set(hits.filter((v) => v.length > 0))).sort(
      (a, b) => b.length - a.length,
    );
    const spans = [];
    for (const phrase of phrases) {
      for (let i = 0; i < text.length;) {
        const found = text.indexOf(phrase, i);
        if (found === -1) break;
        spans.push([found, found + phrase.length]);
        i = found + phrase.length;
      }
    }
    let end = 0,
      html = "";
    for (const [start, stop] of spans.sort((a, b) => a[0] - b[0])) {
      if (start < end) continue;
      html +=
        esc(text.slice(end, start)) +
        "<mark>" +
        esc(text.slice(start, stop)) +
        "</mark>";
      end = stop;
    }
    return html + esc(text.slice(end));
  }
  function detail(i) {
    const l = line(i),
      { r, mark } = l;
    const matches = selectRows(),
      pos = matches.findIndex((o) => o.i === i);
    const [A, B] = getMethods();
    const reason = (letter, method, a) => `<article class="explanation">
 <div><span class="tag ${letter.toLowerCase()}">${letter}</span><strong>${esc(method.name)}</strong>${badge(a.value)}</div>
 <p>${esc(a.reason)}${a.hits.length ? " · " + a.hits.map(esc).join(" / ") : ""}</p></article>`;
    show(
      "기사 검수",
      `<div class="detail-head"><span>번호 ${esc(r.id)}</span><span>${num(pos + 1)} / ${num(matches.length)}</span></div>
 <h3 class="headline">${r.title ? marked(r.title, l.x.hits) : esc(!r.content ? "기사 " + r.id : "제목 없음")}</h3>
 <div class="story">${r.content ? marked(r.content, l.x.hits) : state.data.text ? "본문이 없는 기사입니다." : "원문 없이 저장된 결과입니다."}</div>
 <div class="answer">정답 ${badge(r.label, true)}${l.error ? "<b>오분류</b>" : ""}</div>
 <div class="explanations">${reason("A", A, l.x)}${reason("B", B, l.y)}</div>
 <form id="decision">
 <fieldset><legend>최종 검수</legend><div class="verdicts">${Object.entries(
   actionText,
 )
   .map(
     ([k, v]) =>
       `<label><input type="radio" name="action" value="${k}" required ${mark?.action === k ? "checked" : ""}>${v}</label>`,
   )
   .join("")}</div></fieldset>
 <label>검수 메모 <small>선택</small><textarea maxlength="500" name="note" placeholder="기억할 근거를 남겨 두세요.">${esc(mark?.note || "")}</textarea></label>
 <p class="hint">검수 내용은 원래의 정답과 평가 점수를 바꾸지 않습니다.</p>
 <div class="detail-buttons">
 <div><button type="button" id="prev" aria-label="이전 기사" ${pos <= 0 ? "disabled" : ""}>${icon("prev")}</button>
 <button type="button" id="next" aria-label="다음 기사" ${pos >= matches.length - 1 ? "disabled" : ""}>${icon("next")}</button></div>
 ${mark ? '<button type="button" id="undo">검수 취소</button>' : ""}
 <button class="primary" id="decide" type="submit">${pos === matches.length - 1 ? "검수 반영" : "반영 후 다음"}</button>
 </div></form>`,
      "wide",
    );
    const move = (dest) => {
      if (
        state.editing &&
        !confirm("입력 중인 내용을 버리고 다른 기사로 갈까요?")
      )
        return;
      state.editing = false;
      detail(matches[dest].i);
    };
    $("prev").onclick = () => move(pos - 1);
    $("next").onclick = () => move(pos + 1);
    $("decision").oninput = () => {
      state.editing = true;
    };
    function commit(data) {
      state.editing = false;
      state.dirty = true;
      if (data) state.marks.set(r.id, data);
      else state.marks.delete(r.id);
      state.lines[i] = line(i);
      renderQueue();
      const next = data && matches[pos + 1];
      if (next) {
        detail(next.i);
        return;
      }
      modal.close();
      const btn = $("rows").querySelector('[data-article="' + i + '"]');
      (btn || $("queue-title")).focus({ preventScroll: true });
      toast(
        data
          ? "검수를 반영했습니다. 결과 저장에서 백업하세요."
          : "검수를 취소했습니다.",
      );
    }
    $("decision").onsubmit = (e) => {
      e.preventDefault();
      commit(Object.fromEntries(new FormData(e.currentTarget)));
    };
    if ($("undo"))
      $("undo").onclick = () => {
        if (confirm("이 기사의 검수 내용과 메모를 지울까요?")) commit(null);
      };
  }

  async function ask(url, file, options) {
    const response = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/octet-stream",
        "X-Cliproom-Options": encodeURIComponent(JSON.stringify(options)),
      },
      body: file,
      credentials: "omit",
      redirect: "error",
    });
    const reply = await response.json();
    ok(response.ok, reply.error || "파일을 읽지 못했습니다.");
    return reply;
  }
  function message(e) {
    return e instanceof SyntaxError
      ? "JSON 내용을 확인하세요."
      : e instanceof TypeError
        ? "파일 형식과 로컬 서버 연결을 확인하세요."
        : e.message || "처리하지 못했습니다.";
  }
  const canReplace = () =>
    !state.dirty ||
    confirm(
      "검수를 아직 백업하지 않았습니다. 현재 작업을 닫고 다른 자료로 바꿀까요?",
    );
  const current = () => ++state.ticket;
  state.ticket = 0;
  modal.addEventListener("close", () => {
    current();
  });
  function openFile(compare = false) {
    const list = offline || compare ? ".json" : ".csv,.tsv,.xlsx,.json";
    show(
      compare ? "다른 실행 비교" : "자료 열기",
      `
 <p class="lead">${compare ? "같은 기사와 정답으로 저장한 result.json의 첫 분류 방식을 비교 기준 B로 추가합니다." : offline ? "오프라인 화면에서 결과나 검수 백업 JSON을 열 수 있습니다. CSV와 엑셀은 클립룸 서버에서 여세요." : "기사 파일로 두 가지 로컬 분류 기준을 비교하거나 저장한 검수를 이어가세요."}</p>
 <label class="picker">${icon("open")}<span>파일 선택</span><small>${list.replaceAll(".", "").toUpperCase().split(",").join(" · ")}</small>
 <input id="pick-file" type="file" accept="${list}"></label>
 <p class="hint">${!offline && !compare ? "기사 파일은 최대 6 MiB, 5,000행입니다. 값만 담은 엑셀과 UTF-8 · CP949 CSV를 지원합니다. " : ""}JSON은 최대 40 MiB입니다.</p>
 <p class="hint">${offline ? "이 보고서는 네트워크에 연결하지 않습니다." : "로컬 주소에서 파일을 처리합니다. 이 화면에서 외부 API를 호출하지 않습니다."}</p>
 ${!offline && !compare ? `<div class="bottom"><button id="example">${icon("refresh")}가상 기사 열기</button><button id="template">${icon("save")}CSV 양식</button></div>` : ""}
 <div id="reading" role="status"></div>`,
    );
    if ($("example")) {
      $("example").onclick = () => {
        if (canReplace()) loadExample();
      };
      $("template").onclick = () =>
        download(
          "cliproom-template.csv",
          csv([["id", "title", "content", "label", "pred_a", "pred_b"]]),
          "text/csv",
        );
    }
    $("pick-file").onchange = async (e) => {
      const file = e.currentTarget.files[0];
      if (!file) return;
      e.currentTarget.value = "";
      const token = current();
      $("dialog-error").hidden = true;
      $("reading").textContent = "파일을 확인하고 있습니다.";
      try {
        const type = file.name.split(".").pop().toLowerCase();
        ok(file.size > 0, "빈 파일입니다.");
        if (type === "json") {
          ok(file.size <= 40 * 1024 * 1024, "40 MiB 이하 JSON을 선택하세요.");
          const j = JSON.parse(await file.text());
          const v = await verified(j);
          if (token !== state.ticket || !modal.open) return;
          if (compare) {
            const { data: d } = state;
            ok(
              j.schema === "cliproom/1",
              "실행에서 생성한 result.json을 골라 주세요.",
            );
            ok(
              d.dataset === v.data.dataset &&
                d.labels.every((x, i) => x === v.data.labels[i]) &&
                d.records.length === v.data.records.length &&
                d.records.every((r, i) => {
                  const other = v.data.records[i];
                  return (
                    r.id === other.id &&
                    r.label === other.label &&
                    r.row === other.row
                  );
                }),
              "기사 번호, 순서, 본문 또는 정답이 다릅니다. 같은 자료의 결과를 선택하세요.",
            );
            ok(
              d.methods.length < 8,
              "한 화면에는 최대 8가지 분류 방식을 열 수 있습니다.",
            );
            d.methods.push(v.data.methods[0]);
            state.b = d.methods.length - 1;
            state.dirty = true;
            modal.close();
            render();
            toast("다른 실행을 B에 추가했습니다.");
          } else if (canReplace()) start(v);
          else $("reading").textContent = "";
          return;
        }
        ok(
          !offline && !compare && ["csv", "tsv", "xlsx"].includes(type),
          "지원하는 파일 형식을 확인하세요.",
        );
        ok(file.size <= 6 * 1024 * 1024, "6 MiB 이하의 파일을 선택하세요.");
        await mapping(file, type, 0, token);
      } catch (e) {
        if (token === state.ticket) {
          if ($("reading")) $("reading").textContent = "";
          fail(message(e));
        }
      }
    };
  }
  async function mapping(file, type, sheet, token) {
    const t = await ask("/api/table", file, { type, sheet });
    if (token !== state.ticket || !modal.open) return;
    const row = (key, label) =>
      `<label>${label}<select name="${key}">${choice("", "선택 안 함") + t.columns.map((c) => choice(c, c, t.suggested[key] === c)).join("")}</select></label>`;
    const code = (key, label) =>
      `<label>${label}<input name="${key}" maxlength="24" required value="${esc(t.suggested[key])}"></label>`;
    const preview = t.columns.slice(0, 4);
    show(
      "입력 열 확인",
      `<p class="lead file-name">${esc(file.name)} · ${num(t.records)}건${t.skipped ? " · 빈 행 " + t.skipped + "개 제외" : ""}</p>
 ${t.sheets.length > 1 ? `<label>시트<select id="sheet-name">${t.sheets.map((n, i) => choice(i, n, sheet === i)).join("")}</select></label>` : ""}
 <details class="preview"><summary>처음 3행 미리 보기 · 최대 4열</summary><table><thead><tr>${preview.map((c) => `<th scope="col">${esc(c)}</th>`).join("")}</tr></thead>
 <tbody>${t.sample
   .map(
     (values) =>
       `<tr>${values
         .slice(0, 4)
         .map((v) => `<td>${esc(v.slice(0, 24))}</td>`)
         .join("")}</tr>`,
   )
   .join("")}</tbody></table></details>
 <form id="mapping">
 <h3>기사 정보</h3><p class="hint">제목 또는 본문 중 하나는 선택하세요. 정답이 없으면 분류만 합니다.</p>
 <div class="mapping-grid">${row("title", "제목") + row("content", "본문") + row("id", "고유 번호") + row("label", "정답")}</div>
 <h3>예측과 정답 표기</h3>
 <p class="hint">기존 예측 열이 없으면 두 로컬 기준으로 시작합니다. 표기가 맞지 않는 예측은 판정 불가로 분리합니다.</p>
 <div class="mapping-grid">${row("first", "예측 A") + row("second", "예측 B") + code("positive", "관련 값") + code("negative", "제외 값")}</div>
 <label>예측값 읽기<select id="match"><option value="exact">정확히 일치</option><option value="strip">양끝과 중복 공백 정리</option><option value="casefold">공백 정리 · 대소문자 통합</option><option value="alnum">문자와 숫자만 비교</option></select></label>
 <div class="bottom"><button type="button" id="repick">다른 파일</button><button id="analyze" type="submit" class="primary">${num(t.records)}건 분석</button></div>
 </form>`,
      "wide",
    );
    if ($("sheet-name"))
      $("sheet-name").onchange = async (e) => {
        const id = current();
        $("dialog-error").hidden = true;
        $("analyze").disabled = true;
        try {
          await mapping(file, type, Number(e.currentTarget.value), id);
        } catch (err) {
          if (id === state.ticket) {
            e.target.value = String(sheet);
            $("analyze").disabled = false;
            fail(message(err));
          }
        }
      };
    $("repick").onclick = () => openFile();
    $("mapping").onsubmit = async (e) => {
      e.preventDefault();
      if (!canReplace()) return;
      const fields = Object.fromEntries(new FormData(e.currentTarget));
      const id = current();
      $("analyze").disabled = true;
      $("analyze").textContent = "분석 중…";
      $("dialog-error").hidden = true;
      if ($("sheet-name")) $("sheet-name").disabled = true;
      try {
        const result = await verified(
          await ask("/api/evaluate", file, {
            type,
            sheet,
            mode: $("match").value,
            mapping: fields,
          }),
        );
        if (id === state.ticket && modal.open) start(result);
      } catch (err) {
        if (id !== state.ticket) return;
        if ($("sheet-name")) $("sheet-name").disabled = false;
        $("analyze").disabled = false;
        $("analyze").textContent = num(t.records) + "건 분석";
        fail(message(err));
      }
    };
  }
  function download(name, contents, type) {
    const url = URL.createObjectURL(
      new Blob([contents], { type: type + ";charset=utf-8" }),
    );
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }
  function csv(rows) {
    const cell = (v) => {
      let s = String(v ?? "");
      if (/^\s*[=+\-@＝＋－＠]|^[\r\n\t]/u.test(s)) s = "'" + s;
      return '"' + s.replaceAll('"', '""') + '"';
    };
    return (
      "\ufeff" + rows.map((r) => r.map(cell).join(",")).join("\r\n") + "\r\n"
    );
  }
  function clipping(rows) {
    const entries = rows.map(
      ({ r }, i) =>
        `<article><span>${String(i + 1).padStart(2, "0")}</span><div><h2>${esc(r.title || "제목 없는 기사")}</h2><p>${esc(r.content)}</p></div></article>`,
    );
    return `<!doctype html><html lang="ko"><head><meta charset="utf-8">
      <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
      <meta name="viewport" content="width=device-width,initial-scale=1">
      <title>클립룸 · 관련 기사 모음</title>
      <style>
       *{box-sizing:border-box}body{font:16px/1.8 system-ui,sans-serif;color:#172238;max-width:800px;margin:56px auto;padding:0 26px;overflow-wrap:anywhere;word-break:keep-all}
       header{font-weight:bold;color:#304fc5;margin-bottom:8px}
       h1{font-size:clamp(28px,5vw,42px);letter-spacing:-.05em;line-height:1.3;margin:0;padding-bottom:26px;border-bottom:3px solid}
       h2{font-size:21px;line-height:1.5;margin:0;letter-spacing:-.035em;break-after:avoid}
       article{display:grid;grid-template-columns:34px 1fr;gap:12px;padding:29px 0;border-bottom:1px solid #ccc}
       span{color:#304fc5;font-weight:700;font-variant-numeric:tabular-nums}
       p{white-space:pre-wrap;margin:14px 0 0}footer{font-size:13px;color:#526078;padding-top:18px}
       @media print{body{font-size:11pt;padding:0;margin:0}article{display:block;padding:15pt 0}article span{float:left;padding-right:12px}p{orphans:3;widows:3}}
      </style></head><body><header>Cliproom · 클립룸${state.data.demo ? " · 가상 기사" : ""}</header>
      <main><h1>관련 기사 모음 · ${num(rows.length)}건</h1>${entries.join("")}</main>
      <footer>검수자가 관련으로 선택한 기사입니다. 공유 전 원문 사용 권한을 확인하세요.</footer></body></html>`;
  }
  function printSheet() {
    if (!state.data) return;
    const [a, b] = getMethods(),
      n = a.metrics;
    const scores = [
      ["정확도", "accuracy"],
      ["정밀도", "precision"],
      ["재현율", "recall"],
      ["F1 점수", "f1"],
      ["판정률", "coverage"],
    ];
    const bySide = (m, l) =>
      `<tr><th>${l}</th>${scores.map(([, key]) => "<td>" + pct(m.metrics[key]) + "</td>").join("")}</tr>`;
    const row = (title, keys) =>
      `<tr><th>${title}</th>${keys.map((k) => "<td>" + num(n[k]) + "</td>").join("")}</tr>`;
    const reviewed = state.marks.size;
    $("print-result").innerHTML =
      `<strong>Cliproom &nbsp; / &nbsp; 분류 검수</strong><h1>기사 분류 비교</h1>
      <p>${state.data.demo ? "가상 기사 · " : ""}자료 ${state.data.dataset.slice(0, 12)} &nbsp; | &nbsp; 전체 ${num(n.rows)}건 · 정답 ${num(n.labeled)}건 · 미입력 ${num(n.unlabeled)}건</p>
      <div class="print-config"><p>A &nbsp; ${esc(a.name)}</p><p>B &nbsp; ${esc(b.name)}</p></div>
      <h2>분류 성능</h2>
      <table><thead><tr><th>평가</th>${scores.map(([label]) => "<th>" + label + "</th>").join("")}</tr></thead><tbody>${bySide(a, "A") + bySide(b, "B")}</tbody></table>
      <p>두 판정 차이 ${num(count("diff"))}건 · B에서 A로 변경 시 개선 ${num(count("improved"))}건, 악화 ${num(count("regressed"))}건</p>
      <h2>A 판정 분포</h2>
      <table><thead><tr><th>정답 / 판정</th><th>관련</th><th>제외</th><th>판정 불가</th></tr></thead><tbody>${row("관련", ["tp", "fn", "invalid_pos"]) + row("제외", ["fp", "tn", "invalid_neg"])}</tbody></table>
      <p>전체 중 관련 예측 ${num(n.positive)}건 · 제외 예측 ${num(n.rows - n.positive - n.invalid)}건 · 판정 불가 ${num(n.invalid)}건</p>
      <h2>검수 진행</h2>
      <p>관련 ${num(count("accepted"))}건 · 제외 ${num(count("removed"))}건 · 보류 ${num(count("hold"))}건 · 미검수 ${num(n.rows - reviewed)}건</p>
      <div class="print-note">검수와 검색 필터는 성능 점수에 영향을 주지 않습니다. 판정률은 전체 기사 기준입니다. 다른 점수는 정답이 있는 행만 사용하며 판정 불가는 오답으로 집계합니다. 분모가 0이면 —로 표시합니다.${state.data.demo ? " 가상 기사의 수치는 실제 뉴스 성능을 나타내지 않습니다." : ""}</div>`;
  }
  window.addEventListener("beforeprint", printSheet);
  function exportMenu() {
    const { data: d, marks, a, b } = state;
    const filtered = selectRows();
    const clips = state.lines.filter(picks.accepted[1]);
    show(
      "결과 저장",
      `<p class="lead">자료 ${d.dataset.slice(0, 8)} · 검수 ${num(marks.size)} / ${num(d.records.length)}건</p>
 <div class="save-groups">
 <label class="toggle"><input id="include-text" type="checkbox" ${d.text ? "" : "disabled"}>기사 제목과 본문도 포함</label>
 <p class="hint">${d.text ? "기본 파일에는 원문을 넣지 않습니다. 검수 메모와 기사 번호에 민감한 내용이 있는지 확인하세요." : "원문 없이 저장한 자료입니다. 기사 번호와 검수 메모는 포함됩니다."}</p>
 <button id="backup" class="export-option">${icon("page")}<span>검수 백업 JSON<small>전체 결과와 검수 내용을 다시 열 수 있습니다.</small></span>${icon("save")}</button>
 <button id="export-csv" class="export-option" ${filtered.length ? "" : "disabled"}>${icon("list")}<span>목록 CSV · ${num(filtered.length)}건<small>현재 검색과 필터 적용 · 정답, 예측, 검수와 메모</small></span>${icon("save")}</button>
 <button id="clips" class="export-option" disabled>${icon("page")}<span>관련 기사 모음 HTML · ${num(clips.length)}건<small>${!d.text ? "원문을 포함한 자료가 필요합니다." : clips.length ? "원문 포함을 켜면 관련으로 검수한 기사만 저장합니다. 메모와 번호는 제외합니다." : "기사 검수에서 관련으로 표시한 뒤 원문 포함을 켜세요."}</small></span>${icon("save")}</button>
 <button id="print" class="export-option">${icon("page")}<span>비교 요약 인쇄<small>선택한 두 방식과 검수 집계 · 원문과 메모 제외</small></span>${icon("external")}</button>
 <button id="export-summary" class="export-option">${icon("list")}<span>성능 요약 CSV<small>모든 분류 방식의 집계만 저장</small></span>${icon("save")}</button></div>
 <p class="hint">백업은 브라우저에서 다시 열어 확인하세요. 창을 닫으면 저장하지 않은 작업은 사라집니다.</p>`,
    );
    const slug = "cliproom-" + d.dataset.slice(0, 8);
    $("include-text").onchange = () => {
      $("clips").disabled =
        !clips.length || !d.text || !$("include-text").checked;
    };
    $("clips").onclick = () => {
      if (!clips.length || !d.text || !$("include-text").checked) return;
      download("cliproom-articles.html", clipping(clips), "text/html");
    };
    $("print").onclick = () => {
      modal.close();
      window.print();
    };
    $("backup").onclick = () => {
      const text = $("include-text").checked && d.text;
      const result = {
        ...d,
        text,
        records: text
          ? d.records
          : d.records.map((r) => ({ ...r, title: "", content: "" })),
      };
      const save = JSON.stringify({
        schema: "cliproom-review/1",
        result,
        a,
        b,
        reviews: Array.from(marks, ([id, m]) => ({ id, ...m })),
      });
      if (new Blob([save]).size > 40 * 1024 * 1024) {
        fail("백업이 너무 큽니다. 원문을 빼거나 메모를 줄여 주세요.");
        return;
      }
      download(slug + "-review.json", save, "application/json");
      state.dirty = false;
      modal.close();
      toast("백업 다운로드를 요청했습니다.");
    };
    $("export-csv").onclick = () => {
      const text = $("include-text").checked && d.text;
      const [A, B] = getMethods();
      const rows = [
        [
          "id",
          "row",
          "label",
          "pred_a",
          "pred_b",
          "method_a",
          "method_b",
          "review",
          "memo",
          ...(text ? ["title", "content"] : []),
        ],
        ...filtered.map(({ r, x, y, mark }) => [
          r.id,
          r.row,
          r.label,
          x.value,
          y.value,
          A.name,
          B.name,
          mark ? actionText[mark.action] : "",
          mark?.note,
          ...(text ? [r.title, r.content] : []),
        ]),
      ];
      download(slug + "-rows.csv", csv(rows), "text/csv");
    };
    $("export-summary").onclick = () => {
      const keys = Object.keys(d.methods[0].metrics);
      download(
        slug + "-metrics.csv",
        csv([
          ["method", "selection", ...keys],
          ...d.methods.map((m, i) => [
            m.name,
            i === a ? "A" : i === b ? "B" : "",
            ...keys.map((k) => m.metrics[k]),
          ]),
        ]),
        "text/csv",
      );
    };
  }

  function explain() {
    show(
      "판정과 점수 읽기",
      `<div class="prose">
 <h3>평가 A와 비교 B</h3>
 <p>성능과 판정 분포는 전체 기사 기준입니다. 숫자를 눌러 목록을 좁힐 수 있습니다. B가 틀리고 A가 맞힌 기사를 개선, 반대는 악화로 셉니다. 두 값이 다르더라도 정답이 없거나 둘 다 오답이면 판정 차이에만 넣습니다.</p>
 <h3>집계 방법</h3>
 <p>빈 정답은 채점에서 제외합니다. 정답이 있고 예측이 비었거나 표기와 맞지 않으면 판정 불가입니다. 정확도에서는 오답이며 관련 기사를 놓친 경우 재현율에도 반영합니다. 분모가 0이면 —로 표시합니다.</p>
 <dl><dt>정확도</dt><dd>정답과 일치한 수 ÷ 정답이 있는 수</dd>
 <dt>정밀도</dt><dd>관련 적중 수 ÷ 관련으로 예측한 수</dd>
 <dt>재현율</dt><dd>관련 적중 수 ÷ 실제 관련 기사 수</dd>
 <dt>F1 점수</dt><dd>관련 적중 수의 두 배 ÷ (관련 예측 수 + 실제 관련 기사 수)</dd>
 <dt>판정률</dt><dd>판정 가능한 예측 수 ÷ 전체 기사 수</dd></dl>
 <h3>로컬 기준의 한계</h3>
 <p>키워드 우선은 넓은 단어 목록을 사용합니다. 문맥 우선은 제목과 본문에 나타난 차량 신호, 다른 업종과 부수적인 언급을 구분합니다. 두 방식 모두 자동차 기사에 맞춘 고정 규칙입니다. 실제 분류 성능은 직접 검증하세요.</p>
 ${state.data ? `<p>자료 표시에서 관련은 <b>${esc(state.data.labels[1])}</b>, 제외는 <b>${esc(state.data.labels[0])}</b>입니다. 결과 CSV의 정답과 판정은 각각 1과 0으로 통일합니다.</p>` : ""}
 </div>`,
    );
  }
  $("explain").onclick = explain;
  $("help").onclick = () => {
    show(
      "클립룸 사용법",
      `<div class="prose">
 <h3>1. 기사를 준비하세요</h3>
 <p>${offline ? "지금은 오프라인 보고서입니다. 결과 JSON이나 검수 백업을 열 수 있습니다. 새 엑셀과 CSV를 처리하려면 클립룸 로컬 화면을 실행하세요." : "파일 열기에서 CSV 양식을 받거나 기존 CSV와 XLSX를 선택하세요. 제목이나 본문 열 하나만 있어도 두 로컬 기준으로 기사를 분류합니다. 정답과 외부 예측 열은 선택 사항입니다."}</p>
 <h3>2. 기준을 비교하세요</h3><p>A에 평가할 방식을, B에 대조할 방식을 놓으세요. 다른 실행 비교에서는 같은 자료로 만든 result.json을 선택하세요. 입력 순서, 정답과 번호가 같아야 합니다.</p>
 <h3>3. 오분류를 확인하세요</h3><p>목록에서 제목을 눌러 근거를 살펴보고 관련, 제외 또는 보류로 검수합니다. 검수 메모는 원래 예측과 정답을 바꾸지 않습니다.</p>
 <h3>4. 작업을 보관하세요</h3><p>목록 CSV는 현재 필터로 내보냅니다. 작업을 이어가려면 결과 저장에서 검수 백업 JSON을 받으세요. 원문 포함 여부도 확인하세요. 검수는 이 브라우저에 자동 저장되지 않습니다.</p></div>
 <div class="bottom"><button id="to-score">판정과 점수 읽기 ${icon("next")}</button></div>`,
    );
    $("to-score").onclick = explain;
  };
  $("open").onclick = () => openFile();
  $("load-ref").onclick = () => openFile(true);
  $("export").onclick = exportMenu;
  async function loadExample() {
    const id = current();
    try {
      const doc = offline
        ? JSON.parse(synthetic)
        : await (
            await fetch("/api/sample", {
              credentials: "omit",
              redirect: "error",
            })
          ).json();
      const batch = await verified(doc);
      if (id === state.ticket) start(batch);
    } catch (e) {
      if (id === state.ticket) fail(message(e));
    }
  }
  loadExample();
})();
