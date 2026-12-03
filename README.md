# NutriMeter — Indian & Global Nutrition Diary

A full-stack nutrition and micronutrient tracking web application inspired by Cronometer. Built with **Python (Flask)**, **SQLite**, and **Vanilla HTML/CSS/JavaScript**, NutriMeter combines an offline dataset of **1,014 Indian foods** from the Indian Nutrient Databank (`INDB.xlsx`) with live global/branded food search via the **FatSecret REST API (OAuth 1.0)**.

* **Live Demo:** [nutrimeter-m3rm0t6lk-alone-1d08.vercel.app](https://nutrimeter-m3rm0t6lk-alone-1d08.vercel.app/)
* **Repository:** [github.com/unfazed-07/Food-Nutrition-App](https://github.com/unfazed-07/Food-Nutrition-App)

---

## Core Features

* **Dual Food Database Search (INDB + FatSecret API):**
  * **Indian Nutrient Databank (Offline SQLite):** Instant search across 1,014 Indian dishes (e.g., *Chapati/Roti*, *Dal*, *Paneer*, *Garam Chai*) supporting both **grams** and household **Indian serving units** (*katori*, *tea cup*, *piece*, *bowl*).
  * **FatSecret REST API (OAuth 1.0):** Live lookup for global and packaged foods (`foods.search` and `food.get.v2`) with full serving breakdowns, automatically cached in SQLite when logged.
* **Cronometer-Inspired Diary Interface (`diary.html`):**
  * **Energy Summary Donuts:** Live SVG progress rings for **Consumed**, **Target**, and **Remaining** calories.
  * **Macronutrient Target Bars:** Real-time tracking for **Energy**, **Protein**, **Net Carbs** ($\text{Carbs} - \text{Fibre}$), and **Fat**.
  * **Micronutrient & Lipid Tracking:** Daily completion rings for 8 widely available micronutrients (**Calcium, Iron, Potassium, Sodium, Vitamin A, Vitamin C, Vitamin D, and Dietary Fibre**) plus progress bars for **Saturated Fat, Cholesterol, and Total Sugar**, alongside an overall **Daily Micronutrient Score**.
  * **Hydration & Quick Actions:** Interactive daily water logger (`+250 ml` / `-250 ml`), date navigation stepper, and one-click **Copy Yesterday's
