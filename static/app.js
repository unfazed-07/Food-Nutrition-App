let currentSource = "indb";
let indbCache = [];
let selectedItem = null; // { source, food_code/food_id, food_name, servings: [...] }
let trendData = null;

const CIRC = 251.3; // 2 * PI * 40
const HL_NUTRIENTS = [
  ["calcium_mg", "Calcium", 1000, "mg"],
  ["iron_mg", "Iron", 18, "mg"],
  ["potassium_mg", "Potassium", 3500, "mg"],
  ["sodium_mg", "Sodium", 2300, "mg"],
  ["vit_a_ug", "Vit. A", 900, "µg"],
  ["vit_c_mg", "Vit. C", 90, "mg"],
  ["vit_d_ug", "Vit. D", 15, "µg"],
  ["fibre_g", "Fibre", 30, "g"],
];

function todayISO() {
  return new Date().toLocaleDateString("en-CA");
}

function toast(msg) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(window._tt);
  window._tt = setTimeout(() => el.classList.add("hidden"), 2500);
}

document.addEventListener("DOMContentLoaded", () => {
  const page = document.body.dataset.page;
  if (page === "auth") initAuth();
  if (page === "diary") initDiary();
  if (page === "trends") initTrends();
  if (page === "profile") initProfile();
});

// ================= AUTH =================
function showAuthTab(tab) {
  document.getElementById("login-form").classList.toggle("hidden", tab !== "login");
  document.getElementById("register-form").classList.toggle("hidden", tab !== "register");
  document.getElementById("tab-login").classList.toggle("active", tab === "login");
  document.getElementById("tab-register").classList.toggle("active", tab === "register");
  document.getElementById("auth-msg").textContent = "";
}

function initAuth() {
  document.getElementById("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const res = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username: document.getElementById("login-username").value,
        password: document.getElementById("login-password").value,
      }),
    });
    const d = await res.json();
    if (res.ok) window.location.href = "/diary";
    else document.getElementById("auth-msg").textContent = d.error;
  });

  document.getElementById("register-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const res = await fetch("/api/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username: document.getElementById("reg-username").value,
        password: document.getElementById("reg-password").value,
      }),
    });
    const d = await res.json();
    if (res.ok) window.location.href = "/profile";
    else document.getElementById("auth-msg").textContent = d.error;
  });
}

async function logout() {
  await fetch("/api/logout", { method: "POST" });
  window.location.href = "/";
}

// ================= DIARY =================
function initDiary() {
  const picker = document.getElementById("date-picker");
  picker.value = new URLSearchParams(window.location.search).get("date") || todayISO();
  picker.addEventListener("change", loadDiary);

  const search = document.getElementById("food-search");
  search.addEventListener("input", () => {
    if (currentSource === "indb") runIndbSearch();
  });
  search.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && currentSource === "fatsecret") runFatSecretSearch();
  });

  loadDiary();
}

function shiftDate(days) {
  const p = document.getElementById("date-picker");
  const d = new Date(p.value + "T00:00:00");
  d.setDate(d.getDate() + days);
  p.value = d.toLocaleDateString("en-CA");
  loadDiary();
}

function setSource(src) {
  currentSource = src;
  document.getElementById("src-indb").classList.toggle("active", src === "indb");
  document.getElementById("src-fatsecret").classList.toggle("active", src === "fatsecret");
  document.getElementById("fs-search-btn").classList.toggle("hidden", src !== "fatsecret");
  document.getElementById("food-search").placeholder =
    src === "indb" ? "Search Chapati, Dal, Paneer, Milk..." : "Search global/branded foods (e.g. Oats, Whey, Chicken)...";
  document.getElementById("search-results").innerHTML = "";
  document.getElementById("search-status").textContent = "";
  clearSelected();
}

async function runIndbSearch() {
  const q = document.getElementById("food-search").value.trim();
  const list = document.getElementById("search-results");
  if (q.length < 2) return (list.innerHTML = "");

  const res = await fetch(`/api/foods/indb?q=${encodeURIComponent(q)}`);
  indbCache = await res.json();
  list.innerHTML = indbCache.length
    ? indbCache
        .map(
          (f, i) => `
          <li onclick="selectIndb(${i})">
            <strong>${f.food_name}</strong><br>
            <small style="color:var(--muted);">1 ${f.servings_unit}: ${f.unit_serving_kcal} kcal, ${f.unit_serving_protein_g}g P • 100g: ${f.energy_kcal} kcal</small>
          </li>`
        )
        .join("")
    : `<li style="color:var(--muted);cursor:default;">No Indian DB matches — try switching to FatSecret API!</li>`;
}

async function runFatSecretSearch() {
  const q = document.getElementById("food-search").value.trim();
  if (!q) return;
  const status = document.getElementById("search-status");
  const list = document.getElementById("search-results");
  status.textContent = "Searching FatSecret API...";
  list.innerHTML = "";

  const res = await fetch(`/api/foods/fatsecret?q=${encodeURIComponent(q)}`);
  const d = await res.json();
  if (!res.ok) {
    status.textContent = d.error || "FatSecret error";
    return;
  }
  status.textContent = `Found ${d.items.length} results from FatSecret`;
  list.innerHTML = d.items.length
    ? d.items
        .map(
          (f) => `
          <li onclick="selectFatSecret('${f.food_id}')">
            <strong>${f.food_name}</strong> ${f.brand_name ? `<span class="badge-src">${f.brand_name}</span>` : ""}<br>
            <small style="color:var(--muted);">${f.food_description}</small>
          </li>`
        )
        .join("")
    : `<li style="color:var(--muted);cursor:default;">No FatSecret results found.</li>`;
}

function selectIndb(idx) {
  const f = indbCache[idx];
  selectedItem = {
    source: "indb",
    food_code: f.food_code,
    food_name: f.food_name,
    servings: [
      { unit_type: "serving", description: `1 ${f.servings_unit}`, calories: f.unit_serving_kcal, protein: f.unit_serving_protein_g, carb: f.unit_serving_carb_g, fat: f.unit_serving_fat_g },
      { unit_type: "grams", description: "Grams (g)", calories: f.energy_kcal / 100, protein: f.protein_g / 100, carb: f.carb_g / 100, fat: f.fat_g / 100 },
    ],
  };
  openSelectedPanel();
}

async function selectFatSecret(foodId) {
  document.getElementById("search-status").textContent = "Loading nutrition details...";
  const res = await fetch(`/api/foods/fatsecret/${foodId}`);
  const d = await res.json();
  document.getElementById("search-status").textContent = "";
  if (!res.ok) return toast(d.error || "Could not fetch food details");

  selectedItem = {
    source: "fatsecret",
    food_id: d.food_id,
    food_name: d.food_name,
    servings: d.servings,
  };
  openSelectedPanel();
}

function openSelectedPanel() {
  document.getElementById("selected-box").classList.remove("hidden");
  document.getElementById("sel-name").textContent = selectedItem.food_name;
  const sel = document.getElementById("serving-select");
  sel.innerHTML = selectedItem.servings.map((s, i) => `<option value="${i}">${s.description}</option>`).join("");
  document.getElementById("qty-input").value = 1;
  updatePreview();
}

function clearSelected() {
  selectedItem = null;
  document.getElementById("selected-box").classList.add("hidden");
}

function updatePreview() {
  if (!selectedItem) return;
  const idx = parseInt(document.getElementById("serving-select").value) || 0;
  const qty = parseFloat(document.getElementById("qty-input").value) || 0;
  const s = selectedItem.servings[idx];
  document.getElementById("sel-preview").textContent =
    `${(s.calories * qty).toFixed(1)} kcal • P: ${(s.protein * qty).toFixed(1)}g • C: ${(s.carb * qty).toFixed(1)}g • F: ${(s.fat * qty).toFixed(1)}g`;
}

async function submitFoodLog() {
  if (!selectedItem) return;
  const idx = parseInt(document.getElementById("serving-select").value) || 0;
  const qty = parseFloat(document.getElementById("qty-input").value) || 1;
  const s = selectedItem.servings[idx];

  const payload = {
    source: selectedItem.source,
    log_date: document.getElementById("date-picker").value,
    meal_type: document.getElementById("meal-type").value,
    quantity: qty,
  };

  if (selectedItem.source === "fatsecret") {
    payload.food_id = selectedItem.food_id;
    payload.food_name = selectedItem.food_name;
    payload.serving = s;
  } else {
    payload.food_code = selectedItem.food_code;
    payload.unit_type = s.unit_type;
  }

  const res = await fetch("/api/logs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (res.ok) {
    clearSelected();
    document.getElementById("food-search").value = "";
    document.getElementById("search-results").innerHTML = "";
    toast("Added to diary!");
    loadDiary();
  }
}

async function loadDiary() {
  const date = document.getElementById("date-picker").value;
  const res = await fetch(`/api/logs?date=${date}`);
  if (res.status === 401) return (window.location.href = "/");
  const data = await res.json();
  const u = data.user;
  const m = data.micros || {};

  document.getElementById("user-display").textContent = u.username;
  document.getElementById("snap-cal").textContent = `${u.daily_calorie_goal} kcal`;
  document.getElementById("snap-pro").textContent = `${u.daily_protein_goal} g`;
  document.getElementById("snap-bmi").textContent = u.bmi ? `${u.bmi}` : "Set profile";

  // Water
  const wGoal = u.water_goal_ml || 2500;
  document.getElementById("water-label").textContent = `${data.water_ml} / ${wGoal} ml`;
  document.getElementById("bar-water").style.width = `${Math.min(100, (data.water_ml / wGoal) * 100)}%`;

  // Sum macros & group meals
  let cal = 0, pro = 0, carb = 0, fat = 0;
  const groups = { Breakfast: [], Lunch: [], Dinner: [], Snack: [] };
  data.logs.forEach((it) => {
    cal += it.total_kcal;
    pro += it.total_protein_g;
    carb += it.total_carb_g;
    fat += it.total_fat_g;
    (groups[it.meal_type] = groups[it.meal_type] || []).push(it);
  });

  // Render Diary Groups
  document.getElementById("diary-count").textContent = `${data.logs.length} items`;
  const nonEmpty = Object.entries(groups).filter(([, arr]) => arr.length);
  document.getElementById("diary-list").innerHTML = nonEmpty.length
    ? nonEmpty
        .map(([meal, items]) => {
          const mk = items.reduce((s, x) => s + x.total_kcal, 0).toFixed(0);
          return `
            <div class="meal-block">
              <div class="meal-head"><span>${meal}</span><span>${mk} kcal</span></div>
              ${items
                .map((it) => {
                  const portion = it.serving_label || `${it.quantity} ${it.unit_type === "grams" ? "g" : it.servings_unit}`;
                  const badge = it.source === "fatsecret" ? `<span class="badge-src">FatSecret</span>` : "";
                  return `
                    <div class="meal-item">
                      <div><strong>${it.food_name}</strong>${badge}<br><small>${portion} • P: ${it.total_protein_g}g • C: ${it.total_carb_g}g • F: ${it.total_fat_g}g</small></div>
                      <div style="display:flex;align-items:center;gap:10px;">
                        <strong>${it.total_kcal} kcal</strong>
                        <button class="btn-del" onclick="deleteLog(${it.log_id})">✕</button>
                      </div>
                    </div>`;
                })
                .join("")}
            </div>`;
        })
        .join("")
    : `<p style="text-align:center;color:var(--muted);padding:20px 0;">No foods logged for ${date}.</p>`;

  // Update Energy Summary 3-Rings
  const goalCal = u.daily_calorie_goal || 2000;
  const rem = Math.round(goalCal - cal);
  document.getElementById("val-consumed").textContent = Math.round(cal);
  document.getElementById("val-target").textContent = Math.round(goalCal);
  document.getElementById("val-rem").textContent = Math.abs(rem);
  document.getElementById("lbl-rem").textContent = rem >= 0 ? "Remaining" : "Over";

  const rc = document.getElementById("ring-consumed");
  rc.style.strokeDashoffset = CIRC * (1 - Math.min(1, cal / goalCal));
  rc.classList.toggle("over", cal > goalCal);
  document.getElementById("ring-rem").style.strokeDashoffset = CIRC * (1 - Math.max(0, Math.min(1, rem / goalCal)));

  // Update Macronutrient Bars (Net Carbs = Carbs - Fibre)
  const netCarb = Math.max(0, carb - (m.fibre_g || 0));
  const goalPro = u.daily_protein_goal || 100;
  const goalCarb = Math.round((goalCal * 0.45) / 4);
  const goalFat = Math.round((goalCal * 0.28) / 9);

  const setBar = (val, goal, unit, txtId, pctId, barId) => {
    const pct = Math.round((val / Math.max(goal, 1)) * 100);
    document.getElementById(txtId).textContent = `${val.toFixed(1)} / ${goal} ${unit}`;
    document.getElementById(pctId).textContent = `${pct}%`;
    document.getElementById(barId).style.width = `${Math.min(100, pct)}%`;
  };
  setBar(cal, goalCal, "kcal", "m-cal", "p-cal", "b-cal");
  setBar(pro, goalPro, "g", "m-pro", "p-pro", "b-pro");
  setBar(netCarb, goalCarb, "g", "m-carb", "p-carb", "b-carb");
  setBar(fat, goalFat, "g", "m-fat", "p-fat", "b-fat");

  // Highlighted Nutrient Rings + Overall Score
  const avgPct = renderNutrientRings("highlighted-rings", m);
  document.getElementById("val-score").textContent = `${avgPct}%`;
  document.getElementById("ring-score").style.strokeDashoffset = CIRC * (1 - avgPct / 100);

  // Lipids & Sugars Bars
  const lipids = [
    ["Saturated Fat", m.sat_fat_g || 0, 20, "g"],
    ["Cholesterol", m.cholesterol_mg || 0, 300, "mg"],
    ["Total Sugar", m.sugar_g || 0, 50, "g"],
  ];
  document.getElementById("lipids-bars").innerHTML = lipids
    .map(([name, v, dv, unit]) => {
      const pct = Math.min(100, Math.round((v / dv) * 100));
      const color = v > dv ? "var(--red)" : "#f59e0b";
      return `
        <div class="macro-row" style="margin:0;">
          <div class="m-info"><span><strong>${name}</strong> ${v.toFixed(1)}/${dv}${unit}</span><strong>${pct}%</strong></div>
          <div class="track"><div class="fill" style="width:${pct}%;background:${color};"></div></div>
        </div>`;
    })
    .join("");
}

function renderNutrientRings(containerId, m) {
  let pctSum = 0;
  document.getElementById(containerId).innerHTML = HL_NUTRIENTS.map(([key, label, dv, unit]) => {
    const val = Number(m[key] || 0);
    const pct = Math.round((val / dv) * 100);
    pctSum += Math.min(100, pct);
    const offset = CIRC * (1 - Math.min(1, pct / 100));
    const color = key === "sodium_mg" && pct > 100 ? "var(--red)" : pct >= 80 ? "var(--green)" : "var(--coral)";
    return `
      <div class="hl-ring">
        <svg viewBox="0 0 100 100" class="donut">
          <circle class="d-bg" cx="50" cy="50" r="40"></circle>
          <circle class="d-fill" cx="50" cy="50" r="40" style="stroke:${color};stroke-dashoffset:${offset};"></circle>
        </svg>
        <div class="donut-text"><strong>${pct}%</strong></div>
        <div class="donut-lbl">${label}</div>
        <div class="donut-sub">${val.toFixed(1)} ${unit}</div>
      </div>`;
  }).join("");
  return Math.round(pctSum / HL_NUTRIENTS.length);
}

async function deleteLog(id) {
  await fetch(`/api/logs/${id}`, { method: "DELETE" });
  toast("Removed item");
  loadDiary();
}

async function copyYesterday() {
  const res = await fetch("/api/logs/copy-yesterday", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ date: document.getElementById("date-picker").value }),
  });
  const d = await res.json();
  toast(res.ok ? `Copied ${d.copied} items!` : d.error);
  if (res.ok) loadDiary();
}

async function addWater(delta) {
  await fetch("/api/water", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ date: document.getElementById("date-picker").value, delta_ml: delta }),
  });
  loadDiary();
}

// ================= TRENDS & HISTORY =================
async function initTrends() {
  const res = await fetch("/api/trends");
  if (res.status === 401) return (window.location.href = "/");
  trendData = await res.json();

  document.getElementById("t-streak").textContent = `${trendData.streak} days`;
  document.getElementById("t-active").textContent = `${trendData.active_days} / 7`;
  document.getElementById("t-kcal").textContent = `${trendData.avg_7.kcal} kcal`;
  document.getElementById("t-pro").textContent = `${trendData.avg_7.protein} g`;

  renderTrendChart();
  renderNutrientRings("trend-rings", trendData.avg_micros_7 || {});

  document.getElementById("history-body").innerHTML = trendData.history.length
    ? trendData.history
        .map(
          (r) => `
          <tr>
            <td><strong>${r.log_date}</strong></td>
            <td>${r.items}</td>
            <td>${r.kcal} kcal</td>
            <td>${r.protein} g</td>
            <td>${r.carb}g / ${r.fat}g</td>
            <td>
              <a class="btn-outline-sm" style="text-decoration:none;margin-right:6px;" href="/diary?date=${r.log_date}">Open</a>
              <button class="btn-del" onclick="clearDay('${r.log_date}')">Clear</button>
            </td>
          </tr>`
        )
        .join("")
    : `<tr><td colspan="6" style="text-align:center;color:var(--muted);padding:20px;">No history yet.</td></tr>`;
}

function renderTrendChart() {
  const metric = document.getElementById("trend-metric").value;
  const maxVal = Math.max(...trendData.daily_7.map((d) => d[metric] || 0), 1);
  document.getElementById("trend-chart").innerHTML = trendData.daily_7
    .map((d) => {
      const v = d[metric] || 0;
      const h = Math.round((v / maxVal) * 100);
      return `
        <div class="c-col" onclick="window.location.href='/diary?date=${d.log_date}'" title="Open ${d.log_date}">
          <div class="c-val">${v > 0 ? Math.round(v) : ""}</div>
          <div class="c-bar" style="height:${h}%;"></div>
          <div class="c-day">${d.log_date.slice(5)}</div>
        </div>`;
    })
    .join("");
}

async function clearDay(d) {
  if (!confirm(`Clear all diary logs for ${d}?`)) return;
  await fetch(`/api/logs/date/${d}`, { method: "DELETE" });
  toast(`Cleared ${d}`);
  initTrends();
}

// ================= PROFILE & BMI =================
async function initProfile() {
  const res = await fetch("/api/profile");
  if (res.status === 401) return (window.location.href = "/");
  const u = await res.json();
  if (u.height_cm) document.getElementById("height").value = u.height_cm;
  if (u.weight_kg) document.getElementById("weight").value = u.weight_kg;
  if (u.age) document.getElementById("age").value = u.age;
  if (u.gender) document.getElementById("gender").value = u.gender;
  if (u.activity) document.getElementById("activity").value = u.activity;
  if (u.goal_rate !== null) document.getElementById("goal-rate").value = u.goal_rate;
  if (u.water_goal_ml) document.getElementById("water-goal-input").value = u.water_goal_ml;
  if (u.height_cm && u.weight_kg) renderProfile(u);
}

function renderProfile(u) {
  const h = Number(u.height_cm), w = Number(u.weight_kg), age = Number(u.age || 20);
  const bmi = u.bmi || Number((w / ((h / 100) ** 2)).toFixed(1));
  const bmr = Math.round(10 * w + 6.25 * h - 5 * age + (u.gender === "female" ? -161 : 5));
  const tdee = Math.round(bmr * Number(u.activity || 1.55));
  const cat = bmi < 18.5 ? "Underweight" : bmi < 25 ? "Normal" : bmi < 30 ? "Overweight" : "Obese";

  document.getElementById("bmi-val").textContent = bmi;
  document.getElementById("bmi-cat").textContent = cat;
  document.getElementById("bmr-val").textContent = `${bmr} kcal/day`;
  document.getElementById("tdee-val").textContent = `${tdee} kcal/day`;
  document.getElementById("t-cal-out").textContent = `${u.daily_calorie_goal} kcal`;
  document.getElementById("t-pro-out").textContent = `${u.daily_protein_goal} g`;

  const ptr = document.getElementById("bmi-ptr");
  ptr.classList.remove("hidden");
  ptr.style.left = `${Math.min(98, Math.max(2, ((bmi - 15) / 20) * 100))}%`;
}

async function saveProfile() {
  const payload = {
    height_cm: document.getElementById("height").value,
    weight_kg: document.getElementById("weight").value,
    age: document.getElementById("age").value || 20,
    gender: document.getElementById("gender").value,
    activity: document.getElementById("activity").value,
    goal_rate: document.getElementById("goal-rate").value,
    water_goal_ml: document.getElementById("water-goal-input").value || 2500,
  };
  if (!payload.height_cm || !payload.weight_kg) return toast("Enter height and weight");

  const res = await fetch("/api/profile", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (res.ok) {
    renderProfile({ ...payload, ...(await res.json()) });
    toast("BMI & daily targets saved!");
  }
}