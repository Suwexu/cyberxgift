/* CYBER X GIFT — логика мини-приложения */
(function () {
  "use strict";

  var tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
  var INIT_DATA = tg ? tg.initData : "";

  var CARD = 96, GAP = 8, STEP = CARD + GAP;
  var SPIN_MS = 6200;
  var PLACEHOLDER = "/static/img/placeholder.svg";

  var state = { prizes: [], colors: {}, inventory: [], secondsLeft: 0, spinning: false, spinEnabled: true };

  var $ = function (id) { return document.getElementById(id); };
  var reelEl = $("reel"), frameEl = $("reelFrame");
  var spinBtn = $("spinBtn"), spinLabel = $("spinLabel"), spinNote = $("spinNote");
  var basketGrid = $("basketGrid"), basketEmpty = $("basketEmpty"), basketBadge = $("basketBadge");

  /* ---------------- вспомогательные ---------------- */
  function color(rarity) { return state.colors[rarity] || "#7d92b5"; }
  function img(url) { return url && url.trim() ? url : PLACEHOLDER; }

  function plural(n, one, few, many) {
    var m10 = n % 10, m100 = n % 100;
    if (m10 === 1 && m100 !== 11) return one;
    if (m10 >= 2 && m10 <= 4 && (m100 < 10 || m100 >= 20)) return few;
    return many;
  }

  function clock(sec) {
    sec = Math.max(0, sec | 0);
    var h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    var pad = function (v) { return v < 10 ? "0" + v : "" + v; };
    return h + ":" + pad(m) + ":" + pad(s);
  }

  function toast(text, ms) {
    var el = $("toast");
    el.textContent = text;
    el.hidden = false;
    clearTimeout(el._t);
    el._t = setTimeout(function () { el.hidden = true; }, ms || 3200);
  }

  function haptic(type) {
    if (tg && tg.HapticFeedback) {
      try { tg.HapticFeedback.notificationOccurred(type); } catch (e) {}
    }
  }

  function api(path, body) {
    return fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Init-Data": INIT_DATA },
      body: JSON.stringify(body || {})
    }).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) {
        if (!res.ok) throw new Error(data.detail || "Ошибка " + res.status);
        return data;
      });
    });
  }

  /* ---------------- вкладки ---------------- */
  Array.prototype.forEach.call(document.querySelectorAll(".tab"), function (tab) {
    tab.addEventListener("click", function () {
      document.querySelectorAll(".tab").forEach(function (t) { t.classList.remove("is-active"); });
      document.querySelectorAll(".panel").forEach(function (p) { p.classList.remove("is-visible"); });
      tab.classList.add("is-active");
      $("tab-" + tab.dataset.tab).classList.add("is-visible");
    });
  });

  function openTab(name) {
    var tab = document.querySelector('.tab[data-tab="' + name + '"]');
    if (tab) tab.click();
  }

  /* ---------------- лента ---------------- */
  function cardEl(item) {
    var div = document.createElement("div");
    div.className = "reel-item";
    div.style.setProperty("--rc", color(item.rarity));
    var i = document.createElement("img");
    i.src = img(item.image_url);
    i.alt = item.title || "";
    i.loading = "lazy";
    i.onerror = function () { i.src = PLACEHOLDER; };
    div.appendChild(i);
    return div;
  }

  function renderReel(items) {
    reelEl.innerHTML = "";
    items.forEach(function (item) { reelEl.appendChild(cardEl(item)); });
  }

  function idleReel() {
    var pool = state.prizes.length ? state.prizes : [{ title: "", image_url: "", rarity: "common" }];
    var items = [];
    for (var i = 0; i < 14; i++) items.push(pool[Math.floor(Math.random() * pool.length)]);
    renderReel(items);
    reelEl.style.transition = "none";
    reelEl.style.transform = "translateX(0)";
  }

  function runReel(reel, winIndex) {
    renderReel(reel);
    reelEl.style.transition = "none";
    reelEl.style.transform = "translateX(0)";
    void reelEl.offsetWidth; // форсируем перерисовку, иначе анимация не стартует

    var center = frameEl.clientWidth / 2 - CARD / 2;
    var jitter = (Math.random() * 2 - 1) * (CARD * 0.32);
    var offset = -(winIndex * STEP) + center + jitter;

    reelEl.style.transition = "transform " + SPIN_MS + "ms cubic-bezier(.08,.72,.12,1)";
    reelEl.style.transform = "translateX(" + offset + "px)";
  }

  /* ---------------- корзина ---------------- */
  function cellEl(item) {
    var cell = document.createElement("div");
    cell.className = "cell";
    cell.dataset.id = item.id;
    cell.dataset.left = item.seconds_left;
    cell.dataset.total = Math.max(item.seconds_left, 1);
    cell.style.setProperty("--rc", color(item.rarity));

    var picture = document.createElement("img");
    picture.src = img(item.image_url);
    picture.alt = item.title;
    picture.onerror = function () { picture.src = PLACEHOLDER; };

    var title = document.createElement("p");
    title.className = "cell-title";
    title.textContent = item.title;

    var timer = document.createElement("p");
    timer.className = "cell-timer";
    timer.textContent = "сгорит через " + clock(item.seconds_left);

    var track = document.createElement("div");
    track.className = "track";
    var bar = document.createElement("span");
    bar.style.width = "100%";
    track.appendChild(bar);

    var btn = document.createElement("button");
    btn.className = "btn-take";
    btn.textContent = "Забрать";
    btn.addEventListener("click", function () { claim(item.id, btn, cell); });

    cell.appendChild(picture);
    cell.appendChild(title);
    cell.appendChild(timer);
    cell.appendChild(track);
    cell.appendChild(btn);
    return cell;
  }

  function renderBasket(items, newId) {
    state.inventory = items;
    basketGrid.innerHTML = "";
    items.forEach(function (item) {
      var cell = cellEl(item);
      if (newId && item.id === newId) cell.classList.add("is-new");
      basketGrid.appendChild(cell);
    });
    basketEmpty.hidden = items.length > 0;
    basketBadge.hidden = items.length === 0;
    basketBadge.textContent = items.length;
  }

  function removeCell(cell) {
    cell.classList.add("is-gone");
    setTimeout(function () {
      cell.remove();
      var left = basketGrid.children.length;
      basketEmpty.hidden = left > 0;
      basketBadge.hidden = left === 0;
      basketBadge.textContent = left;
    }, 450);
  }

  function claim(dropId, btn, cell) {
    btn.disabled = true;
    btn.textContent = "Забираем…";
    api("/api/claim", { drop_id: dropId }).then(function (data) {
      haptic("success");
      toast("Приз забран. Мы свяжемся с тобой в боте.");
      removeCell(cell);
      state.inventory = data.inventory || [];
    }).catch(function (err) {
      btn.disabled = false;
      btn.textContent = "Забрать";
      toast(err.message);
      if (/сгорел|вышло/i.test(err.message)) removeCell(cell);
    });
  }

  /* ---------------- шансы ---------------- */
  function renderChances(prizes) {
    var list = $("chancesList");
    list.innerHTML = "";
    prizes.forEach(function (p) {
      var li = document.createElement("li");
      li.className = "chance";
      li.style.setProperty("--rc", color(p.rarity));

      var picture = document.createElement("img");
      picture.src = img(p.image_url);
      picture.alt = "";
      picture.onerror = function () { picture.src = PLACEHOLDER; };

      var body = document.createElement("div");
      body.className = "chance-body";
      var t = document.createElement("div");
      t.className = "chance-title";
      t.textContent = p.title;
      var d = document.createElement("div");
      d.className = "chance-desc";
      d.textContent = p.description || "";
      body.appendChild(t);
      body.appendChild(d);

      var pct = document.createElement("div");
      pct.className = "chance-pct";
      pct.textContent = p.chance + "%";

      li.appendChild(picture);
      li.appendChild(body);
      li.appendChild(pct);
      list.appendChild(li);
    });
  }

  /* ---------------- кнопка и таймеры ---------------- */
  function paintButton() {
    if (state.spinning) {
      spinBtn.disabled = true;
      spinLabel.textContent = "Крутим…";
      spinNote.textContent = "";
      return;
    }
    if (!state.spinEnabled) {
      spinBtn.disabled = true;
      spinLabel.textContent = "Кейсы закрыты";
      spinNote.textContent = "загляни позже";
      return;
    }
    if (state.secondsLeft > 0) {
      spinBtn.disabled = true;
      spinLabel.textContent = clock(state.secondsLeft);
      spinNote.textContent = "до следующего кейса";
    } else {
      spinBtn.disabled = false;
      spinLabel.textContent = "Открыть кейс";
      spinNote.textContent = "бесплатно";
    }
  }

  setInterval(function () {
    if (state.secondsLeft > 0) {
      state.secondsLeft--;
      if (!state.spinning) paintButton();
    }

    Array.prototype.forEach.call(basketGrid.children, function (cell) {
      if (cell.classList.contains("is-gone")) return;
      var left = parseInt(cell.dataset.left, 10) - 1;
      cell.dataset.left = left;
      var timer = cell.querySelector(".cell-timer");
      var bar = cell.querySelector(".track span");
      if (left <= 0) {
        timer.textContent = "сгорел";
        removeCell(cell);
        return;
      }
      timer.textContent = "сгорит через " + clock(left);
      timer.classList.toggle("is-urgent", left < 3600);
      bar.style.width = Math.max(0, (left / parseInt(cell.dataset.total, 10)) * 100) + "%";
    });
  }, 1000);

  /* ---------------- выигрыш ---------------- */
  function showWin(drop) {
    var modal = $("winModal"), card = $("winCard");
    card.style.setProperty("--rc", color(drop.rarity));
    $("winImg").src = img(drop.image_url);
    $("winTitle").textContent = drop.title;
    $("winRarity").textContent = drop.rarity;
    modal.hidden = false;

    var flash = $("flash");
    flash.style.setProperty("--fc", color(drop.rarity));
    flash.classList.remove("is-on");
    void flash.offsetWidth;
    flash.classList.add("is-on");
  }

  $("winToBasket").addEventListener("click", function () {
    $("winModal").hidden = true;
    openTab("basket");
  });

  /* ---------------- прокрутка ---------------- */
  spinBtn.addEventListener("click", function () {
    if (state.spinning || spinBtn.disabled) return;
    state.spinning = true;
    paintButton();

    api("/api/spin").then(function (data) {
      runReel(data.reel, data.winning_index);
      haptic("warning");

      setTimeout(function () {
        state.spinning = false;
        state.secondsLeft = data.seconds_left;
        paintButton();
        renderBasket(data.inventory, data.drop.id);
        showWin(data.drop);
        haptic("success");
      }, SPIN_MS + 120);
    }).catch(function (err) {
      state.spinning = false;
      paintButton();
      toast(err.message);
      haptic("error");
      if (/через/i.test(err.message)) loadState();
    });
  });

  /* ---------------- загрузка ---------------- */
  function loadState() {
    return api("/api/state").then(function (data) {
      state.prizes = data.prizes || [];
      state.colors = data.colors || {};
      state.secondsLeft = data.seconds_left || 0;
      state.spinEnabled = data.spin_enabled !== false;

      $("brandSub").textContent = "бесплатный кейс раз в " +
        data.cooldown_hours + " " + plural(data.cooldown_hours, "час", "часа", "часов");
      $("hint").textContent = "Приз падает в корзину. Забери его в течение " +
        data.claim_window_hours + " " + plural(data.claim_window_hours, "часа", "часов", "часов") +
        ", иначе он сгорит.";

      var chip = $("userChip");
      chip.hidden = false;
      $("userName").textContent = data.user.name;
      var avatar = $("userAvatar");
      if (data.user.photo_url) { avatar.src = data.user.photo_url; } else { avatar.hidden = true; }

      renderChances(state.prizes);
      renderBasket(data.inventory || []);
      idleReel();
      paintButton();
    }).catch(function (err) {
      spinLabel.textContent = "Ошибка";
      spinNote.textContent = err.message;
      toast("Открой приложение через бота: " + err.message, 6000);
    });
  }

  if (tg) {
    tg.ready();
    tg.expand();
    if (tg.setHeaderColor) { try { tg.setHeaderColor("#07090f"); } catch (e) {} }
    if (tg.disableVerticalSwipes) { try { tg.disableVerticalSwipes(); } catch (e) {} }
  }
  loadState();
})();
