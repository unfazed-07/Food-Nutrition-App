let selectedFood = null;

// --- Page Initialization ---
document.addEventListener("DOMContentLoaded", () => {
  // Auth page handlers
  const loginForm = document.getElementById("login-form");
  const regForm = document.getElementById("register-form");
  if (loginForm) loginForm.addEventListener("submit", handleLogin);
  if (regForm) regForm.addEventListener("submit", handleRegister);

  // Dashboard page handlers
  const datePicker = document.getElementById("date-picker");
  const searchInput = document.getElementById("food-search");
  if (datePicker) {
    datePicker.value = new Date().toISOString().split("T")[0];
    datePicker.addEventListener("change", loadDailyLogs);
    loadDailyLogs();
  }
  if (searchInput) {
    searchInput.addEventListener("input", handleSearch);
  }
});

// --- Auth Functions ---
function showTab(tab) {
  document.getElementById("login-form").classList.toggle("hidden", tab !== "login");
  document.getElementById("register-form").classList.toggle("hidden", tab !== "register");
  document.getElementById("tab-login").classList.toggle("active", tab === "login");
  document.getElementById("tab-register").classList.toggle("active", tab === "register");
}

async function handleLogin(e) {
  e.preventDefault();
  const res = await fetch("/api/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      username: document.getElementById("login-username").value,
      password: document.getElementById("login-password").value,
    }),
  });
  const data = await res.json();
  if (res.ok) window.location.href = "/dashboard";
  else document.getElementById("auth-msg").textContent = data.error;
}

async function handleRegister(e) {
  e.preventDefault();
  const res = await fetch("/api/register", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      username: document.getElementById("reg-username").value,
      password: document.getElementById("reg-password").value,
      daily_calorie_goal: document.getElementById("reg-cal").value,
      daily_protein_goal: document.getElementById("reg-pro").value,
    }),
  });
  const data = await res.json();
  if (res.ok) window.location.href = "/dashboard";
  else document.getElementById("auth-msg").textContent = data.error;
}

async function logout() {
  await fetch("/api/logout", { method: "POST" });
  window.location.href = "/";
}

// --- Food Search & Selection ---
async function handleSearch(e) {
  const q = e.target.value.trim();
  const list = document.getElementById("search-results");
  if (q.length < 2) {
    list.innerHTML = "";
    return;
  }

  const res = await fetch(`/api/foods?q=${encodeURIComponent(q)}`);
  const foods = await res.json();

  list.innerHTML = foods
    .map(
      (f, idx) => `
      <li onclick='selectFood(${JSON.stringify(f).replace(/'/g, "&#39;")})'>
        <strong>${f.food_name}</strong><br>
        <small>1 ${f.servings_unit}: ${f.unit_serving_kcal} kcal, ${f.unit_serving_protein_g}g P | 100g: ${f.energy_kcal} kcal</small>
      </li>`
    )
    .join("");
}

function selectFood(food) {
  selectedFood = food;
  document.getElementById("selected-food-box").classList.remove("hidden");
  document.getElementById("selected-food-name").textContent = food.food_name;
  const unitSelect = document.getElementById("unit-type");
  unitSelect.options[0].text = `Serving (${food.servings_unit})`;
  document.getElementById("quantity").value = 1;
}

// --- Add, Load & Delete Meal Logs ---
async function logFood() {
  if (!selectedFood) return;
  const payload = {
    food_code: selectedFood.food_code,
    log_date: document.getElementById("date-picker").value,
    meal_type: document.getElementById("meal-type").value,
    unit_type: document.getElementById("unit-type").value,
    quantity: document.getElementById("quantity").value,
  };

  const res = await fetch("/api/logs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

  if (res.ok) {
    document.getElementById("selected-food-box").classList.add("hidden");
    document.getElementById("food-search").value = "";
    document.getElementById("search-results").innerHTML = "";
    loadDailyLogs();
  }
}

async function loadDailyLogs() {
  const date = document.getElementById("date-picker").value;
  const res = await fetch(`/api/logs?date=${date}`);
  if (res.status === 401) {
    window.location.href = "/";
    return;
  }

  const data = await res.json();
  document.getElementById("user-display").textContent = data.user.username;
  document.getElementById("goal-cal").textContent = data.user.daily_calorie_goal;
  document.getElementById("goal-pro").textContent = data.user.daily_protein_goal;

  let cal = 0, pro = 0, carb = 0, fat = 0;
  const tbody = document.getElementById("logs-body");

  tbody.innerHTML = data.logs
    .map((item) => {
      cal += item.total_kcal;
      pro += item.total_protein_g;
      carb += item.total_carb_g;
      fat += item.total_fat_g;
      const unitLabel = item.unit_type === "grams" ? "g" : item.servings_unit;
      return `
        <tr>
          <td>${item.meal_type}</td>
          <td>${item.food_name}</td>
          <td>${item.quantity} ${unitLabel}</td>
          <td>${item.total_kcal}</td>
          <td>${item.total_protein_g}g</td>
          <td><button onclick="deleteLog(${item.log_id})" style="background:#ef4444;padding:4px 8px;">X</button></td>
        </tr>`;
    })
    .join("");

  document.getElementById("sum-cal").textContent = cal.toFixed(1);
  document.getElementById("sum-pro").textContent = pro.toFixed(1);
  document.getElementById("sum-carb").textContent = carb.toFixed(1);
  document.getElementById("sum-fat").textContent = fat.toFixed(1);
}

async function deleteLog(logId) {
  await fetch(`/api/logs/${logId}`, { method: "DELETE" });
  loadDailyLogs();
}