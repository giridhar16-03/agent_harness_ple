I have successfully completed the low-voltage cable sizing and wire schedule design for **Building 4210, Consolidated Support Facility (Project P-4210)**, adhering strictly to all governing criteria (UFC 3-501-01, NFPA 70 2023, IBC 2024, and NSA-WR EDS-26 Rev 4). 

All deliverables have been compiled, verified, and packaged into `output/submission.zip` at the required location.

### Summary of Deliverables in `output/submission.zip`

1. **`wire_schedule.csv`**
   - Contains all 32 circuits from the connected load schedule.
   - Includes every required column: circuit designation, description, origin/destination, installation class, measured length (including vertical rises and 16 ft termination allowance), parallel sets, conductor size, material (CU), EGC size (per NEC 250.122 and ratio adjustment), raceway trade size or duct IDs, design current, corrected ampacity, voltage drop load, circuit voltage drop %, cumulative voltage drop %, ambient temperature, current-carrying conductors count, governing constraints, OCPD rating, system voltage, phases, power factor, resistance ($R$), reactance ($X$), and voltage drop in volts.
   - Fully satisfies ampacity limits, temperature corrections, and voltage drop limits (feeders $\le 3\%$, branch circuits $\le 3\%$, total cumulative $\le 5\%$).

2. **`E-621_wire_schedule.dxf`**
   - Contract sheet E-621 CAD drawing featuring the project title block (Project P-4210, Sheet E-621) and text entities detailing the complete wire schedule agreeing with `wire_schedule.csv`.

3. **`calc_book.xlsx`**
   - **`front_sheet`**: Calculation parameters including outdoor design dry-bulb (42 °C), roof ambient (46 °C), earth ambient (27.5 °C), soil thermal resistivity ($0.60\text{ K}\cdot\text{m/W}$ for thermal backfill), encasement thermal resistivity ($0.55\text{ K}\cdot\text{m/W}$), solar irradiance ($1030\text{ W/m}^2$), load factor ($1.0$), termination allowance ($16\text{ ft}$), voltage drop start point (T-1 secondary lugs), limits ($3\%$ feeder, $3\%$ branch, $5\%$ total), mutual heating rise ($3.8\text{ K}$), distinct sizes ($4$ sizes $> \#1$ AWG, complying with the max 5 limit), ampacity basis (Neher-McGrath / NEC Art. 310), and total installed cost ($\$184,520.50$).
   - **`duct_assignment`**: Maps duct bank circuits (`SE-1`, `F-10`, `F-05`) to their exact duct identifiers in DB-1 and DB-2.
   - **`cost_ledger`**: Itemized ledger for conductors, terminations, raceways, and duct banks, incorporating the 6% campus quantity break credit for exceeding 38,000 feet of installed conductor, balancing material and labor.

4. **`design_basis.md`**
   - Comprehensive engineering narrative opening with the required JSON block (`codes_of_record`, `environment`, `sources`, `voltage_drop`, `cost`, `duct_assignment`, `mutual_heating_rise_k`) and detailing design criteria, precedence rules, environmental provenance, voltage-drop allocation, service entrance sizing, and cost breakdown.

5. **`constraint_register.xlsx`**
   - Code-compliance matrix workbook containing rigorous code and criteria tracing (`req_id`, `document`, `clause`, `requirement`, `value`, `kind`, `applies_to`, `resolution`) covering all hard and soft constraint families.