# UCI Household Electric Power Consumption — Data Quality Report

> **Important Limitation:** This dataset contains **household electricity consumption measurements** (1-minute resolution, 2006–2010). It is **not** distribution transformer telemetry and is never represented as real transformer sensor measurements in GridGuard AI.

## 1. Row Count Summary

| Stage | Row Count |
| --- | ---: |
| Original raw dataset | 2,075,259 |
| Invalid timestamp rows dropped | 0 |
| Duplicate timestamps removed | 0 |
| Rows dropped (extended gaps > 60 steps) | 25,151 |
| Cleaned dataset | 2,050,108 |
| Feature dataset (after causal lag/rolling warm-up) | 2,048,668 |

- **Time Range:** `2006-12-16T17:24:00` to `2010-11-26T21:02:00`
- **Out-of-order transitions detected before sorting:** 0
- **Cells imputed via causal forward-fill (`limit=60`):** 5,796

## 2. Missing Values Before Handling

| Column | Missing Count | Missing % |
| --- | ---: | ---: |
| `Global_active_power` | 25,979 | 1.2518% |
| `Global_reactive_power` | 25,979 | 1.2518% |
| `Voltage` | 25,979 | 1.2518% |
| `Global_intensity` | 25,979 | 1.2518% |
| `Sub_metering_1` | 25,979 | 1.2518% |
| `Sub_metering_2` | 25,979 | 1.2518% |
| `Sub_metering_3` | 25,979 | 1.2518% |

## 3. Invalid Physical Values Detected & Nulled

| Column | Invalid Count |
| --- | ---: |
| `Global_active_power` | 0 |
| `Global_reactive_power` | 0 |
| `Voltage` | 0 |
| `Global_intensity` | 0 |
| `Sub_metering_1` | 0 |
| `Sub_metering_2` | 0 |
| `Sub_metering_3` | 0 |

## 4. Leakage-Safe Feature Engineering & Chronological Split

- **Imputation Policy:** Causal forward-fill only (`ffill(limit=60)`); no backward-fill or centered interpolation is used.
- **Rolling Window Policy:** All rolling means and standard deviations use `.shift(1)` prior to rolling aggregation so values at timestamp `t` never leak into features at `t`.
- **Feature Columns (29 total):** `timestamp, Global_active_power, Global_reactive_power, Voltage, Global_intensity, Sub_metering_1, Sub_metering_2, Sub_metering_3, hour, day, day_of_week, month, is_weekend, apparent_power_kva, power_factor, sub_metering_total_wh, unmetered_active_energy_wh, global_active_power_lag_1, voltage_lag_1, global_active_power_lag_15, voltage_lag_15, global_active_power_lag_60, voltage_lag_60, global_active_power_lag_1440, voltage_lag_1440, global_active_power_roll_mean_15, global_active_power_roll_std_15, global_active_power_roll_mean_60, global_active_power_roll_std_60`
- **Chronological Split (70% / 15% / 15%):**
  - Train: 1,434,067 rows (`2006-12-17T17:24:00` -> `2009-09-14T00:02:00`)
  - Validation: 307,300 rows (`2009-09-14T00:03:00` -> `2010-04-18T21:38:00`)
  - Test: 307,301 rows (`2010-04-18T21:39:00` -> `2010-11-26T21:02:00`)
