# Industrial Predictive Maintenance Guide

This reference guide supports risk triage and maintenance planning for rotating/milling equipment monitored with temperature, rotational speed, torque, and tool-wear telemetry.

> **Important:** Treat machine-learning predictions and risk levels as decision-support indicators, not guarantees of failure. Always consult the machine's OEM manual for certified operating limits and lockout/tagout (LOTO) safety procedures before servicing equipment.

---

## 1. Power & Mechanical Load Risk (Power Failure Indicators)

**Signals to investigate:**
- Elevated mechanical power output derived from torque and rotational speed (`P = torque * rotational_speed * pi / 30`).
- Sudden spikes in torque at constant speed, or sustained high-speed operation under heavy cutting load.

**Recommended actions:**
- Reduce rotational speed or feed/cutting load to lower torque demand.
- Inspect spindle bearings, drive belts, couplings, and lubrication quality for added mechanical resistance.
- Verify electrical power supply stability and motor current draw against OEM baseline logs.

---

## 2. Cooling & Thermal Dissipation Risk (Heat Dissipation Failure Indicators)

**Signals to investigate:**
- Narrowing temperature difference between process temperature and ambient air temperature (`temp_difference = process_temp - air_temp`).
- Rising air or process temperatures during steady-state load.

**Recommended actions:**
- Inspect cooling fans, heat exchangers, coolant flow rate, and filter cleanliness.
- Check ambient ventilation around the enclosure and clear blocked air intakes.
- Verify coolant concentration and temperature sensor calibration before clearing the alert.

---

## 3. Tool Wear & Overstrain Risk (Tool Wear / Overstrain Failure Indicators)

**Signals to investigate:**
- High cumulative tool wear (`tool_wear` in minutes) combined with elevated torque (`wear_progression = tool_wear * torque`).
- Surface finish degradation, increased vibration, or higher spindle load during identical operations.

**Recommended actions:**
- Inspect cutting inserts/edges for chipping, built-up edge, or flank wear.
- Schedule tool replacement before continued operation escalates torque demand or damages the workpiece.
- Review tool-life tracking intervals by material grade and machine quality type (`L`, `M`, `H`).

---

## 4. General Escalation & Risk-Level Workflow

- **LOW:** Continue routine monitoring and log operating trends.
- **MODERATE:** Schedule a preventive inspection at the next planned shift break; check coolant, lubrication, and wear logs.
- **HIGH:** Reduce load if operationally safe, perform targeted inspection of the top contributing parameters, and stage replacement parts.
- **CRITICAL:** Follow site safety and lockout/tagout procedures, halt non-essential operation, and perform immediate technician inspection before restarting.
