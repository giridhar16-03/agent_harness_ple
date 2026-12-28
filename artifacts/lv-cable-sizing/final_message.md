I have completed the design and generated the complete submission package for the low-voltage wire schedule of Building 4210, Consolidated Support Facility (Project P-4210).

The required package has been successfully compiled and saved to `/filesystem/electrical__lv_cable_sizing__blind/output/submission.zip`.

### Summary of Deliverables in `output/submission.zip`

1. **`wire_schedule.csv`**
   - **Contents**: Exactly 32 rows corresponding to every circuit in the connected load schedule (18 branch/motor circuits, 13 feeders, and 1 service entrance), with all 27 required audit columns.
   - **Key Results**: Conductor types (XHHW-2 copper), sizes, parallel sets, EGC sizes, raceway trade sizes, duct IDs, corrected ampacities, design currents, operating ambient temperatures, current-carrying conductors, voltage drops (individual and cumulative), overcurrent device ratings, system voltages, phases, power factors, resistances, reactances, and governing constraints.

2. **`E-621_wire_schedule.dxf`**
   - **Contents**: Contract drawing sheet E-621 carrying the project title block, sheet identification, and text entities representing the wire schedule and circuit data, fully aligned with `wire_schedule.csv`.

3. **`calc_book.xlsx`**
   - **Contents**: Excel calculation workbook featuring exactly three sheets:
     - `front_sheet`: Environmental parameters (outdoor design dry bulb 42 °C, roof ambient 46 °C, earth ambient 27.45 °C, soil/backfill thermal resistivity 0.60 K·m/W, encasement resistivity 0.55 K·m/W, solar irradiance 1030 W/m², load factor 1.0, termination allowance 8 ft, voltage drop limits and start point, mutual heating rise, tray sum OD, distinct large sizes limit of 5, ampacity basis, and total installed cost).
     - `duct_assignment`: Duct-bank circuit parallel set to duct mapping for DB-1 and DB-2.
     - `cost_ledger`: Detailed project cost breakdown for conductor supply/pull, terminations, and raceways at project unit prices, including material and labor content and campus quantity break discount.

4. **`design_basis.md`**
   - **Contents**: Engineering narrative opening with a structured JSON configuration block detailing codes of record, environmental parameters, data sources, voltage drop parameters, cost totals, duct assignments, and mutual heating rise, followed by comprehensive prose addressing design decisions, criteria compliance, and code precedence.

5. **`constraint_register.xlsx`**
   - **Contents**: Code-compliance matrix workbook containing 25 hard requirement rows with source documents, clauses, values, units, applicability, and engineering resolutions, fulfilling all benchmark criteria.