let selectedFood = null;

document.addEventListener("DOMContentLoaded", () => {
  const loginForm = document.getElementById("login-form");
  const regForm = document.getElementById("register-form");
  if (loginForm) loginForm.addEventListener("submit", handleLogin);
  if (regForm) regForm.addEventListener("submit", handleRegister);

  const datePicker = document.getElementById("date-picker");
  const searchInput = document.getElementById("food-search");
  if (datePicker) {
    datePicker.value = new Date().toISOString().split("T")[0];
    datePicker.addEventListener("change", loadDailyLogs);
    loadDailyLogs();
  }
  if (searchInput) searchInput.addEventListener("input", handleSearch);
});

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

function getBmiCategory(bmi) {
  if (!bmi) return "";
  if (bmi < 18.5) return "Underweight";
  if (bmi < 25) return "Normal";
  if (bmi < 30) return "Overweight";
  return "Obese";
}

async function saveProfile() {
  const height_cm = document.getElementById("height").value;
  const weight_kg = document.getElementById("weight").value;
  if (!height_cm || !weight_kg) return alert("Enter both height and weight.");

  const res = await fetch("/api/profile", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      height_cm,
      weight_kg,
      age: document.getElementById("age").value || 20,
      gender: document.getElementById("gender").value,
      activity: document.getElementById("activity").value,
      goal_rate: document.getElementById("goal-rate").value,
    }),
  });

  if (res.ok) {
    const data = await res.json();
    document.getElementById("bmi-display").textContent = `BMI: ${data.bmi} (${getBmiCategory(data.bmi)})`;
    document.getElementById("goal-cal").textContent = data.daily_calorie_goal;
    document.getElementById("goal-pro").textContent = data.daily_protein_goal;
  }
}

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
      (f) => `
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
  document.getElementById("unit-type").options[0].text = `Serving (${food.servings_unit})`;
  document.getElementById("quantity").value = 1;
}

async function logFood() {
  if (!selectedFood) return;
  const res = await fetch("/api/logs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      food_code: selectedFood.food_code,
      log_date: document.getElementById("date-picker").value,
      meal_type: document.getElementById("meal-type").value,
      unit_type: document.getElementById("unit-type").value,
      quantity: document.getElementById("quantity").value,
    }),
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
  const u = data.user;
  document.getElementById("user-display").textContent = u.username;
  document.getElementById("goal-cal").textContent = u.daily_calorie_goal;
  document.getElementById("goal-pro").textContent = u.daily_protein_goal;

  if (u.height_cm) document.getElementById("height").value = u.height_cm;
  if (u.weight_kg) document.getElementById("weight").value = u.weight_kg;
  if (u.age) document.getElementById("age").value = u.age;
  if (u.gender) document.getElementById("gender").value = u.gender;
  if (u.activity) document.getElementById("activity").value = u.activity;
  if (u.goal_rate !== null) document.getElementById("goal-rate").value = u.goal_rate;
  if (u.bmi) document.getElementById("bmi-display").textContent = `BMI: ${u.bmi} (${getBmiCategory(u.bmi)})`;

  let cal = 0, pro = 0, carb = 0, fat = 0;
  document.getElementById("logs-body").innerHTML = data.logs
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