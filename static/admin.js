/* CYBER X GIFT — админ-панель */
(function () {
  "use strict";

  var tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
  var INIT_DATA = tg && tg.initData ? tg.initData : "";
  var TOKEN_KEY = "cxg_admin_token";
  var token = localStorage.getItem(TOKEN_KEY) || "";
  var PLACEHOLDER = "/static/img/placeholder.svg";

  var $ = function (id) { return document.getElementById(id); };

  function toast(text, ms) {
    var el = $("toast");
    el.textContent = text;
    el.hidden = false;
    clearTimeout(el._t);
    el._t = setTimeout(function () { el.hidden = true; }, ms || 3000);
  }

  function headers(extra) {
    var h = extra || {};
    if (INIT_DATA) h["X-Init-Data"] = INIT_DATA;
    if (token) h["Authorization"] = "Bearer " + token;
    return h;
  }

  function request(path, options) {
    options = options || {};
    options.headers = headers(options.headers);
    return fetch("/api/admin" + path, options).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) {
        if (res.status === 401 || res.status === 403) {
          token = "";
          localStorage.removeItem(TOKEN_KEY);
          showLogin(data.detail || "Нужен вход");
          throw new Error(data.detail || "Нет доступа");
        }
        if (!res.ok) throw new Error(data.detail || "Ошибка " + res.status);
        return data;
      });
    });
  }

  function getJSON(path) { return request(path, { method: "GET" }); }

  function sendJSON(path, method, body) {
    return request(path, {
      method: method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {})
    });
  }

  /* ---------------- вход ---------------- */
  function showLogin(message) {
    $("appView").hidden = true;
    $("loginView").hidden = false;
    if (message) $("loginError").textContent = message;
  }

  function showApp() {
    $("loginView").hidden = true;
    $("appView").hidden = false;
    loadAll();
  }

  $("loginBtn").addEventListener("click", function () {
    var pwd = $("pwd").value;
    if (!pwd) return;
    $("loginBtn").disabled = true;
    fetch("/api/admin/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password: pwd })
    }).then(function (res) {
      return res.json().then(function (data) {
        if (!res.ok) throw new Error(data.detail || "Ошибка входа");
        return data;
      });
    }).then(function (data) {
      token = data.token;
      localStorage.setItem(TOKEN_KEY, token);
      $("loginError").textContent = "";
      showApp();
    }).catch(function (err) {
      $("loginError").textContent = err.message;
    }).finally(function () {
      $("loginBtn").disabled = false;
    });
  });

  $("pwd").addEventListener("keydown", function (e) {
    if (e.key === "Enter") $("loginBtn").click();
  });

  $("logoutBtn").addEventListener("click", function () {
    token = "";
    localStorage.removeItem(TOKEN_KEY);
    showLogin("");
  });

  $("refreshBtn").addEventListener("click", function () { loadAll(); toast("Обновлено"); });

  /* ---------------- вкладки ---------------- */
  document.querySelectorAll(".tab").forEach(function (tab) {
    tab.addEventListener("click", function () {
      document.querySelectorAll(".tab").forEach(function (t) { t.classList.remove("is-active"); });
      document.querySelectorAll(".panel").forEach(function (p) { p.classList.remove("is-visible"); });
      tab.classList.add("is-active");
      $("p-" + tab.dataset.tab).classList.add("is-visible");
    });
  });

  /* ---------------- сводка ---------------- */
  function loadStats() {
    return getJSON("/overview").then(function (data) {
      var labels = [
        ["users", "Игроков"], ["users_24h", "Новых за 24 ч"],
        ["spins", "Прокруток"], ["spins_24h", "Прокруток за 24 ч"],
        ["in_baskets", "Лежит в корзинах"], ["pending_claims", "Ждут выдачи"],
        ["expired", "Сгорело"], ["active_prizes", "Активных призов"]
      ];
      $("statCards").innerHTML = labels.map(function (pair) {
        return '<div class="stat"><b>' + (data[pair[0]] || 0) + "</b><span>" + pair[1] + "</span></div>";
      }).join("");
    });
  }

  /* ---------------- призы ---------------- */
  function prizeForm(values) {
    $("prizeId").value = values.id || "";
    $("title").value = values.title || "";
    $("desc").value = values.description || "";
    $("image").value = values.image_url || "";
    $("rarity").value = values.rarity || "common";
    $("weight").value = values.weight != null ? values.weight : 100;
    $("stock").value = values.stock != null ? values.stock : "";
    $("sort").value = values.sort_order != null ? values.sort_order : 0;
    $("active").checked = values.is_active !== false;
    $("formTitle").textContent = values.id ? "Правка приза #" + values.id : "Новый приз";
    $("preview").src = values.image_url || PLACEHOLDER;
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  $("resetForm").addEventListener("click", function () { prizeForm({}); });
  $("image").addEventListener("input", function () { $("preview").src = $("image").value || PLACEHOLDER; });

  $("file").addEventListener("change", function () {
    var file = $("file").files[0];
    if (!file) return;
    var form = new FormData();
    form.append("file", file);
    toast("Загружаем картинку…");
    request("/upload", { method: "POST", body: form }).then(function (data) {
      $("image").value = data.url;
      $("preview").src = data.url;
      toast("Картинка загружена");
    }).catch(function (err) { toast(err.message); });
  });

  $("savePrize").addEventListener("click", function () {
    var stockRaw = $("stock").value.trim();
    var body = {
      title: $("title").value.trim(),
      description: $("desc").value.trim(),
      image_url: $("image").value.trim(),
      rarity: $("rarity").value,
      weight: parseInt($("weight").value, 10) || 0,
      stock: stockRaw === "" ? null : parseInt(stockRaw, 10),
      is_active: $("active").checked,
      sort_order: parseInt($("sort").value, 10) || 0
    };
    if (!body.title) { toast("Впиши название приза"); return; }

    var id = $("prizeId").value;
    var call = id ? sendJSON("/prizes/" + id, "PUT", body) : sendJSON("/prizes", "POST", body);
    call.then(function () {
      toast(id ? "Приз обновлён" : "Приз добавлен");
      prizeForm({});
      loadPrizes();
      loadStats();
    }).catch(function (err) { toast(err.message); });
  });

  function loadPrizes() {
    return getJSON("/prizes").then(function (data) {
      var rows = data.items.map(function (p) {
        return "<tr>" +
          '<td data-label="Картинка"><img src="' + (p.image_url || PLACEHOLDER) + '" alt="" onerror="this.src=\'' + PLACEHOLDER + "'\"></td>" +
          '<td data-label="Название"><b>' + escapeHtml(p.title) + "</b><div class=\"muted\">" + escapeHtml(p.description || "") + "</div></td>" +
          '<td data-label="Редкость"><span class="pill">' + p.rarity + "</span></td>" +
          '<td data-label="Вес">' + p.weight + "</td>" +
          '<td data-label="Шанс">' + p.chance + "%</td>" +
          '<td data-label="Остаток">' + (p.stock == null ? "∞" : p.stock) + "</td>" +
          '<td data-label="Статус">' + (p.is_active ? "активен" : '<span class="muted">выключен</span>') + "</td>" +
          '<td data-label="Действия"><div class="actions">' +
            '<button class="ghost" data-edit="' + p.id + '">Править</button>' +
            '<button class="ghost danger" data-del="' + p.id + '">Удалить</button>' +
          "</div></td></tr>";
      }).join("");

      $("prizeTable").innerHTML =
        "<thead><tr><th></th><th>Название</th><th>Редкость</th><th>Вес</th><th>Шанс</th><th>Остаток</th><th>Статус</th><th></th></tr></thead><tbody>" +
        (rows || '<tr><td colspan="8" class="muted">Призов пока нет</td></tr>') + "</tbody>";

      $("prizeTable").querySelectorAll("[data-edit]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          var prize = data.items.filter(function (p) { return p.id == btn.dataset.edit; })[0];
          if (prize) prizeForm(prize);
        });
      });
      $("prizeTable").querySelectorAll("[data-del]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          if (!confirm("Удалить приз? Выпавшие копии у игроков останутся.")) return;
          request("/prizes/" + btn.dataset.del, { method: "DELETE" }).then(function () {
            toast("Приз удалён");
            loadPrizes();
          }).catch(function (err) { toast(err.message); });
        });
      });
    });
  }

  /* ---------------- заявки ---------------- */
  function loadClaims() {
    var status = $("claimFilter").value;
    return getJSON("/drops?status=" + status).then(function (data) {
      var rows = data.items.map(function (d) {
        var when = d.claimed_at || d.created_at;
        var action = d.status === "claimed"
          ? '<button class="ghost" data-fulfill="' + d.id + '">Отметить выданным</button>'
          : '<span class="muted">' + statusLabel(d.status) + "</span>";
        return "<tr>" +
          '<td data-label="#">' + d.id + "</td>" +
          '<td data-label="Приз"><img src="' + (d.image_url || PLACEHOLDER) + '" alt="" onerror="this.src=\'' + PLACEHOLDER + "'\"> " + escapeHtml(d.title) + "</td>" +
          '<td data-label="Игрок">' + escapeHtml(d.user_name) + '<div class="muted">' + d.user_id + "</div></td>" +
          '<td data-label="Когда">' + fmtDate(when) + "</td>" +
          '<td data-label="Статус"><span class="pill">' + statusLabel(d.status) + "</span></td>" +
          '<td data-label="Действие">' + action + "</td></tr>";
      }).join("");

      $("claimTable").innerHTML =
        "<thead><tr><th>#</th><th>Приз</th><th>Игрок</th><th>Когда</th><th>Статус</th><th></th></tr></thead><tbody>" +
        (rows || '<tr><td colspan="6" class="muted">Пусто</td></tr>') + "</tbody>";

      $("claimTable").querySelectorAll("[data-fulfill]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          var note = prompt("Комментарий игроку (необязательно), например промокод:", "");
          if (note === null) return;
          sendJSON("/drops/" + btn.dataset.fulfill + "/fulfill", "POST", { note: note }).then(function () {
            toast("Отмечено выданным, игроку ушло сообщение");
            loadClaims();
            loadStats();
          }).catch(function (err) { toast(err.message); });
        });
      });
    });
  }

  $("claimFilter").addEventListener("change", loadClaims);

  /* ---------------- игроки ---------------- */
  var searchTimer;
  $("userSearch").addEventListener("input", function () {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(loadUsers, 350);
  });

  function loadUsers() {
    var q = encodeURIComponent($("userSearch").value.trim());
    return getJSON("/users?q=" + q).then(function (data) {
      var rows = data.items.map(function (u) {
        return "<tr>" +
          '<td data-label="Игрок">' + escapeHtml(u.name) + '<div class="muted">' + u.id + "</div></td>" +
          '<td data-label="Прокруток">' + u.spins_total + "</td>" +
          '<td data-label="Последняя">' + (u.last_spin_at ? fmtDate(u.last_spin_at) : "—") + "</td>" +
          '<td data-label="Статус">' + (u.is_banned ? '<span class="pill">заблокирован</span>' : "активен") + "</td>" +
          '<td data-label="Действия"><div class="actions">' +
            '<button class="ghost" data-reset="' + u.id + '">Сбросить кулдаун</button>' +
            '<button class="ghost danger" data-ban="' + u.id + '">' + (u.is_banned ? "Разблокировать" : "Заблокировать") + "</button>" +
          "</div></td></tr>";
      }).join("");

      $("userTable").innerHTML =
        "<thead><tr><th>Игрок</th><th>Прокруток</th><th>Последняя</th><th>Статус</th><th></th></tr></thead><tbody>" +
        (rows || '<tr><td colspan="5" class="muted">Никого не нашли</td></tr>') + "</tbody>";

      $("userTable").querySelectorAll("[data-reset]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          sendJSON("/users/" + btn.dataset.reset + "/reset-cooldown", "POST").then(function () {
            toast("Кулдаун сброшен");
            loadUsers();
          }).catch(function (err) { toast(err.message); });
        });
      });
      $("userTable").querySelectorAll("[data-ban]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          sendJSON("/users/" + btn.dataset.ban + "/toggle-ban", "POST").then(function () {
            toast("Готово");
            loadUsers();
          }).catch(function (err) { toast(err.message); });
        });
      });
    });
  }

  /* ---------------- настройки ---------------- */
  function loadSettings() {
    return getJSON("/settings").then(function (s) {
      $("cooldown").value = s.spin_cooldown_hours;
      $("window").value = s.claim_window_hours;
      $("appTitle").value = s.app_title;
      $("spinEnabled").checked = s.spin_enabled;
    });
  }

  $("saveSettings").addEventListener("click", function () {
    sendJSON("/settings", "PUT", {
      spin_cooldown_hours: parseInt($("cooldown").value, 10) || 24,
      claim_window_hours: parseInt($("window").value, 10) || 24,
      app_title: $("appTitle").value.trim() || "CYBER X GIFT",
      spin_enabled: $("spinEnabled").checked
    }).then(function () {
      toast("Настройки сохранены");
    }).catch(function (err) { toast(err.message); });
  });

  /* ---------------- утилиты ---------------- */
  function escapeHtml(text) {
    return String(text || "").replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }

  function fmtDate(iso) {
    if (!iso) return "—";
    var d = new Date(iso);
    return d.toLocaleString("ru-RU", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
  }

  function statusLabel(status) {
    return { pending: "в корзине", claimed: "ждёт выдачи", fulfilled: "выдано", expired: "сгорело" }[status] || status;
  }

  function loadAll() {
    loadStats().catch(function () {});
    loadPrizes().catch(function () {});
    loadClaims().catch(function () {});
    loadUsers().catch(function () {});
    loadSettings().catch(function () {});
  }

  /* ---------------- старт ---------------- */
  if (tg) { tg.ready(); tg.expand(); }

  if (INIT_DATA || token) {
    getJSON("/overview").then(showApp).catch(function () { showLogin(""); });
  } else {
    showLogin("");
  }
})();
