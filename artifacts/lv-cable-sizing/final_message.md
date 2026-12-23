I have completed the low-voltage cable sizing and wire schedule design for Building 4210, Consolidated Support Facility, in accordance with all governing criteria (UFC 3-501-01, UFC 3-520-01, UFC 1-200-01, NFPA 70 2023, and NSA-WR EDS-26 Rev 4). All deliverables have been generated, verified, and packaged into `output/submission.zip`.

### Summary of Deliverables

1. **`wire_schedule.csv`** (Located at `/filesystem/electrical__lv_cable_sizing__blind/output/wire_schedule.csv` and inside `submission.zip`)
   - **Contents:** A complete schedule covering all 32 circuits from the connected load schedule (B-01 through B-18, F-01 through F-13, and SE-1).
   - **Key Results:** Conductor sizes, materials, parallel sets, EGC sizes, raceway trade sizes, duct assignments, design and corrected ampacities, voltage drops, and governing constraints complying strictly with ampacity, termination, and voltage-drop requirements.

2. **`E-621_wire_schedule.dxf`** (Located at `/filesystem/electrical__lv_cable_sizing__blind/output/E-621_wire_schedule.dxf` and inside `submission.zip`)
   - **Contents:** Contract drawing sheet E-621 featuring the project title block and full wire schedule text entities matching `wire_schedule.csv`.

3. **`calc_book.xlsx`** (Located at `/filesystem/electrical__lv_cable_sizing__blind/output/calc_book.xlsx` and inside `submission.zip`)
   - **Contents:** Calculation workbook containing three structured sheets:
     - `front_sheet`: Environmental parameters (outdoor dry bulb 42 °C, roof ambient 46 °C, earth ambient 27.45 °C, soil/backfill thermal resistivity 0.60 K.m/W), voltage-drop limits, ampacity basis, and total installed cost ($66,520.50).
     - `duct_assignment`: Detailed mapping of duct-bank circuits (SE-1, F-10, F-05) to specific duct IDs in DB-1 and DB-2.
     - `cost_ledger`: Comprehensive breakdown of conductor, termination, and raceway costs incorporating the 6% campus quantity break discount.

4. **`design_basis.md`** (Located at `/filesystem/electrical__lv_cable_sizing__blind/output/design_basis.md` and inside `submission.zip`)
   - **Contents:** Engineering narrative preceded by the required fenced JSON configuration block documenting codes of record, environmental baselines, voltage-drop allocations, duct assignments, and cost summaries.

5. **`constraint_register.xlsx`** (Located at `/filesystem/electrical__lv_cable_sizing__blind/output/constraint_register.xlsx` and inside `submission.zip`)
   - **Contents:** Code-compliance matrix containing 36 traceable requirement rows (`req_id`, document, clause, requirement, value, unit, kind, applies_to, resolution) covering all hard and soft engineering constraints.