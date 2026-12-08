"use strict";

/*
 * デモプレイ（デモ環境だけで読み込む。templates/base.html）
 *
 * 1. 自動デモ：シナリオの手順（demo/scenarios.py の autoplay）を順に実行する。
 *    入力欄へ1文字ずつ入力し、ボタンを押し、操作の説明を画面下の帯に表示する。
 *    画面の移動（文書の読み直し・navigate.js の本文の差し替え）をまたいで続けるため、
 *    進み具合は sessionStorage に保存し、読み直した画面で続きから再開する。
 *    続けて再生（playlist）では、データを初期化してから全シナリオを順に実行する。
 *    途中で失敗したときは「初期化してもう一度再生」で、データを戻して同じシナリオを最初からやり直せる。
 * 2. テストシナリオ画面：「試した」のチェック・自動デモの速さの記録（localStorage）、初期化の確認。
 *    自動デモが最後まで動いたシナリオは、自動で「試した」にする。
 */
(() => {
  const STATE_KEY = "demo-autoplay";
  const SPEED_KEY = "demo-autoplay-speed";
  const DONE_KEY = "demo-done";
  const VIEW_KEY = "demo-autoplay-view";
  const SPEEDS = { slow: 1.7, normal: 1, fast: 0.45 };
  const WAIT_LIMIT_MS = 15000;
  const OPTIONAL_WAIT_MS = 2500;
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const readJson = (id) => {
    const element = document.getElementById(id);
    try { return element ? JSON.parse(element.textContent) : null; } catch { return null; }
  };
  const config = readJson("demo-config") || {};

  const storage = {
    get(key, area = window.sessionStorage) {
      try { return JSON.parse(area.getItem(key)); } catch { return null; }
    },
    set(key, value, area = window.sessionStorage) {
      try { area.setItem(key, JSON.stringify(value)); } catch { /* 保存できない環境では続きから再開しない */ }
    },
    remove(key, area = window.sessionStorage) {
      try { area.removeItem(key); } catch { /* 何もしない */ }
    },
  };

  const speedFactor = () => SPEEDS[storage.get(SPEED_KEY, window.localStorage)] || 1;
  const pause = (ms) => new Promise((resolve) => { window.setTimeout(resolve, ms); });
  const sleep = (ms) => pause(ms * speedFactor());

  /* ------------------------------------------------------------------
     画面下の説明の帯
  ------------------------------------------------------------------ */
  let panel = null;
  let stopped = false;
  let highlighted = null;
  let failedState = null;

  function buildPanel() {
    if (panel) return panel;
    panel = document.createElement("section");
    panel.className = "demo-player";
    panel.setAttribute("aria-labelledby", "demo-player-title");
    panel.innerHTML = `
      <div class="demo-player__head">
        <p class="demo-player__title" id="demo-player-title"><i class="fa-solid fa-play" aria-hidden="true"></i> <span data-player-title></span></p>
        <p class="demo-player__count" data-player-count></p>
      </div>
      <p class="demo-player__caption" data-player-caption role="status" aria-live="polite"></p>
      <div class="demo-player__actions">
        <a class="demo-player__link" data-player-guide hidden>シナリオ一覧へ戻る</a>
        <button type="button" class="demo-player__button demo-player__button--secondary" data-player-retry hidden>初期化してもう一度再生</button>
        <button type="button" class="demo-player__button" data-player-stop>停止</button>
      </div>`;
    document.body.appendChild(panel);
    panel.querySelector("[data-player-stop]").addEventListener("click", () => stop());
    panel.querySelector("[data-player-retry]").addEventListener("click", () => retry());
    const guide = panel.querySelector("[data-player-guide]");
    guide.href = config.guideUrl || "/demo/";
    return panel;
  }

  function show({ title, count, caption }) {
    const element = buildPanel();
    if (title !== undefined) element.querySelector("[data-player-title]").textContent = title;
    if (count !== undefined) element.querySelector("[data-player-count]").textContent = count;
    if (caption !== undefined) element.querySelector("[data-player-caption]").textContent = caption;
    // 画面を読み直した直後も同じ表示を出せるように覚えておく。
    storage.set(VIEW_KEY, {
      title: element.querySelector("[data-player-title]").textContent,
      count: element.querySelector("[data-player-count]").textContent,
      caption: element.querySelector("[data-player-caption]").textContent,
    });
  }

  function finish(caption, { failed = false } = {}) {
    failedState = failed ? storage.get(STATE_KEY) : null;
    storage.remove(STATE_KEY);
    unhighlight();
    show({ caption });
    if (!panel) return;
    panel.classList.add("demo-player--finished");
    panel.querySelector("[data-player-guide]").hidden = false;
    panel.querySelector("[data-player-retry]").hidden = !failedState;
    const button = panel.querySelector("[data-player-stop]");
    button.textContent = "閉じる";
    button.onclick = () => { panel.remove(); panel = null; };
  }

  function stop() {
    stopped = true;
    finish("自動デモを停止しました。ここからはご自身で操作できます。");
  }

  /** デモデータを初期化してから、失敗したシナリオを最初から再生し直す（続けて再生の残りも引き継ぐ）。 */
  function retry() {
    if (!failedState) return;
    storage.set(STATE_KEY, { ...failedState, index: 0, vars: {} });
    resetThenRun();
  }

  /** 初期化（ログアウトしてシナリオ画面へ戻る）のあと、保存した手順を最初から実行する。 */
  function resetThenRun() {
    show({ caption: "デモデータを初期化しています…" });
    post(config.resetUrl, {});
  }

  function markDone(id) {
    const done = new Set(storage.get(DONE_KEY, window.localStorage) || []);
    done.add(id);
    storage.set(DONE_KEY, [...done], window.localStorage);
  }

  function highlight(element) {
    unhighlight();
    highlighted = element;
    element.classList.add("demo-target");
    element.scrollIntoView({ block: "center", behavior: reduceMotion ? "auto" : "smooth" });
  }

  function unhighlight() {
    highlighted?.classList.remove("demo-target");
    highlighted = null;
  }

  /* ------------------------------------------------------------------
     対象の要素を探す・待つ
  ------------------------------------------------------------------ */
  const isVisible = (element) => element.getClientRects().length > 0;

  function find(step) {
    let candidates;
    try {
      candidates = [...document.querySelectorAll(step.target)];
    } catch {
      return null;
    }
    if (step.text) {
      // exact のときは対象そのものの文字だけ、それ以外は対象を含む行・カードの文字も見る。
      candidates = candidates.filter((element) => {
        if (element.textContent.includes(step.text)) return true;
        if (step.exact) return false;
        return element.closest("li, tr, article, section")?.textContent.includes(step.text);
      });
    }
    return candidates.find(isVisible) || null;
  }

  function onExpectedPage(step) {
    if (step.path && !window.location.pathname.startsWith(step.path)) return false;
    if (step.query && !window.location.search.includes(step.query)) return false;
    return true;
  }

  async function waitFor(step) {
    const deadline = Date.now() + (step.optional ? OPTIONAL_WAIT_MS : WAIT_LIMIT_MS);
    while (!stopped) {
      if (onExpectedPage(step)) {
        const element = step.target ? find(step) : document.body;
        if (element) return element;
      }
      if (Date.now() > deadline) return null;
      await pause(200);
    }
    return null;
  }

  /* ------------------------------------------------------------------
     操作
  ------------------------------------------------------------------ */
  function csrfToken() {
    const field = document.querySelector('input[name="csrfmiddlewaretoken"]');
    if (field) return field.value;
    const cookie = document.cookie.split("; ").find((item) => item.startsWith("csrftoken="));
    return cookie ? decodeURIComponent(cookie.split("=")[1]) : "";
  }

  function post(url, fields) {
    const form = document.createElement("form");
    form.method = "post";
    form.action = url;
    form.hidden = true;
    Object.entries({ csrfmiddlewaretoken: csrfToken(), ...fields }).forEach(([name, value]) => {
      if (value === undefined || value === null) return;
      const input = document.createElement("input");
      input.type = "hidden";
      input.name = name;
      input.value = value;
      form.appendChild(input);
    });
    document.body.appendChild(form);
    form.submit();
  }

  /** 「{{名前}}」を、remember で覚えた値に置き換える。 */
  const expand = (text, vars) => String(text ?? "").replace(/\{\{(\w+)\}\}/g, (_, name) => vars?.[name] ?? "");

  function fillInto(element, value) {
    element.focus();
    element.value = value;
    element.dispatchEvent(new Event("input", { bubbles: true }));
    element.dispatchEvent(new Event("change", { bubbles: true }));
  }

  async function typeInto(element, text) {
    element.focus();
    element.value = "";
    element.dispatchEvent(new Event("input", { bubbles: true }));
    for (const character of text) {
      if (stopped) return;
      element.value += character;
      element.dispatchEvent(new Event("input", { bubbles: true }));
      await sleep(70);
    }
    element.dispatchEvent(new Event("change", { bubbles: true }));
  }

  const ROLE_LABELS = { employee: "一般社員", admin: "業務管理者", admin2: "業務管理者（2人目）" };

  /** 1つの手順を実行する。"navigating"（画面を読み直す）・true（続ける）・false（失敗）を返す。 */
  async function perform(step, advance, vars) {
    switch (step.do) {
      case "login":
        show({ caption: `「${ROLE_LABELS[step.role] || step.role}」でログインします。` });
        await sleep(1200);
        advance();
        post(config.loginUrl, { role: step.role, next: step.next });
        return "navigating";
      case "logout":
        show({ caption: "いったんログアウトします。" });
        await sleep(900);
        advance();
        post(config.logoutUrl, {});
        return "navigating";
      case "go":
        show({ caption: step.say || "画面を開きます。" });
        await sleep(1000);
        advance();
        window.location.assign(step.url);
        return "navigating";
      default:
        break;
    }

    const element = await waitFor(step);
    if (!element) {
      if (step.optional && !stopped) {
        advance();
        return true;
      }
      return false;
    }
    if (step.do === "waitFor") {
      advance();
      return true;
    }
    if (step.do === "remember") {
      const value = "value" in element ? element.value : element.textContent.trim();
      advance({ [step.as]: value });
      return true;
    }
    highlight(element);
    if (step.say) show({ caption: step.say });
    await sleep(step.do === "say" ? 2600 : 1400);
    if (stopped) return true;

    if (step.do === "type") {
      await typeInto(element, expand(step.value, vars));
      await sleep(500);
    } else if (step.do === "fill") {
      fillInto(element, expand(step.value, vars));
      await sleep(800);
    } else if (step.do === "check") {
      element.checked = true;
      element.dispatchEvent(new Event("input", { bubbles: true }));
      element.dispatchEvent(new Event("change", { bubbles: true }));
      await sleep(700);
    } else if (step.do === "click") {
      advance();
      unhighlight();
      element.click();
      if (step.navigates) return "navigating";
      await sleep(900);
      return true;
    }
    advance();
    return true;
  }

  /**
   * 左メニューを閉じていると、手順の対象（メニューの項目など）が見えず自動デモが止まるため、開いておく。
   * app.js の「開く」ボタンを押して、表示と Cookie の両方を開いた状態にする。
   */
  function openSideMenu() {
    if (!document.querySelector(".app-frame--side-collapsed")) return;
    document.querySelector(".app-side__collapse")?.click();
  }

  async function run() {
    stopped = false;
    openSideMenu();
    const saved = storage.get(STATE_KEY);
    if (saved?.scenario) refreshScripts(saved);
    while (!stopped) {
      const state = storage.get(STATE_KEY);
      if (!state || !state.scenario) return;
      const steps = state.scenario.steps || [];
      const step = steps[state.index];
      if (!step) {
        markDone(state.scenario.id);
        const [next, ...rest] = state.queue || [];
        if (next) {
          show({ caption: `「${state.scenario.title}」が終わりました。次は「${next.title}」です。` });
          await sleep(2600);
          if (stopped) return;
          storage.set(STATE_KEY, { scenario: next, index: 0, vars: {}, queue: rest });
          continue;
        }
        finish(state.queue
          ? "すべての自動デモが終わりました。続きはご自身で操作してみてください。"
          : "自動デモが終わりました。続きはご自身で操作してみてください。");
        return;
      }
      const remaining = state.queue ? `（残り ${state.queue.length} 件）` : "";
      show({ title: state.scenario.title, count: `${state.index + 1} / ${steps.length}${remaining}` });
      const advance = (remembered) => {
        if (!stopped) {
          storage.set(STATE_KEY, {
            ...state, index: state.index + 1, vars: { ...state.vars, ...remembered },
          });
        }
      };
      const result = await perform(step, advance, state.vars || {});
      if (result === "navigating") return;
      if (!result && !stopped) {
        finish("画面の内容が想定と違うため、自動デモを止めました。すでに試した操作でデータが変わっている可能性があります。"
          + "「初期化してもう一度再生」で、データを元に戻して最初から再生できます。", { failed: true });
        return;
      }
    }
  }

  const scriptFor = (scripts, id) => (scripts[id] ? { id, ...scripts[id] } : null);

  function start(id) {
    const scenario = scriptFor(readJson("demo-autoplay-scripts") || {}, id);
    if (!scenario) return;
    if (scenario.needsReset && !window.confirm(
      "このシナリオで使うデータは、すでに操作済みです。デモデータを最初の状態に戻してから再生します。よろしいですか？",
    )) return;
    storage.set(STATE_KEY, { scenario, index: 0, vars: {} });
    panel?.remove();
    panel = null;
    if (scenario.needsReset) {
      buildPanel();
      show({ title: scenario.title, count: "" });
      resetThenRun();
      return;
    }
    run();
  }

  /**
   * シナリオ画面では、手順を画面の最新の JSON で読み直す。
   * 初期化したあとは、審査中の申請の番号などが変わっていることがあるため。
   */
  function refreshScripts(state) {
    const scripts = readJson("demo-autoplay-scripts");
    if (!scripts || state.index !== 0) return state;
    const fresh = (scenario) => scriptFor(scripts, scenario.id) || scenario;
    const refreshed = { ...state, scenario: fresh(state.scenario), queue: state.queue?.map(fresh) };
    storage.set(STATE_KEY, refreshed);
    return refreshed;
  }

  /** すべての自動デモを続けて再生する（最初にデータを初期化する）。 */
  function startAll() {
    const scripts = readJson("demo-autoplay-scripts") || {};
    const order = readJson("demo-autoplay-playlist") || Object.keys(scripts);
    const [first, ...rest] = order.map((id) => scriptFor(scripts, id)).filter(Boolean);
    if (!first) return;
    const message = `デモデータを初期化してから、${rest.length + 1}件の自動デモを順番に再生します。`
      + "途中の「停止」でいつでも止められます。よろしいですか？";
    if (!window.confirm(message)) return;
    storage.set(STATE_KEY, { scenario: first, index: 0, vars: {}, queue: rest });
    panel?.remove();
    panel = null;
    buildPanel();
    show({ title: "すべての自動デモ", count: "" });
    resetThenRun();
  }

  /* ------------------------------------------------------------------
     テストシナリオ画面
  ------------------------------------------------------------------ */
  function setUpGuide() {
    document.querySelectorAll("[data-demo-autoplay]").forEach((button) => {
      button.addEventListener("click", () => start(button.dataset.demoAutoplay));
    });
    document.querySelector("[data-demo-autoplay-all]")?.addEventListener("click", startAll);

    const speed = document.querySelector("[data-demo-speed]");
    if (speed) {
      speed.value = storage.get(SPEED_KEY, window.localStorage) || "normal";
      speed.addEventListener("change", () => storage.set(SPEED_KEY, speed.value, window.localStorage));
    }

    const progress = document.querySelector("[data-demo-progress]");
    const boxes = [...document.querySelectorAll("[data-demo-done]")];
    const done = new Set(storage.get(DONE_KEY, window.localStorage) || []);
    const update = () => {
      boxes.forEach((box) => box.closest("[data-demo-scenario]")?.classList.toggle("demo-scenario--done", box.checked));
      if (progress) progress.textContent = `試したシナリオ：${boxes.filter((box) => box.checked).length} / ${progress.dataset.total}`;
    };
    boxes.forEach((box) => {
      box.checked = done.has(box.dataset.demoDone);
      box.addEventListener("change", () => {
        if (box.checked) done.add(box.dataset.demoDone); else done.delete(box.dataset.demoDone);
        storage.set(DONE_KEY, [...done], window.localStorage);
        update();
      });
    });
    update();

    document.querySelector("[data-demo-reset]")?.addEventListener("submit", (event) => {
      if (!window.confirm("デモデータを初期状態に戻します。試した操作の結果は消え、ログインも解除されます。よろしいですか？")) {
        event.preventDefault();
        return;
      }
      storage.remove(DONE_KEY, window.localStorage);
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    setUpGuide();
    const state = storage.get(STATE_KEY);
    if (!state) return;
    // 次の手順の対象を待つ間も、タイトルと説明が空欄にならないようにする。
    const view = storage.get(VIEW_KEY);
    show({
      title: view?.title || state.scenario?.title || "",
      count: view?.count || "",
      caption: view?.caption || "次の操作を準備しています…",
    });
    window.setTimeout(run, 500);
  });
})();
