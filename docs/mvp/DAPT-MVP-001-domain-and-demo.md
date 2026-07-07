# DAPT-MVP-001 - First Supported Domain and Demo Scenario

Status: approved for MVP implementation
Date: 2026-07-06
Epic: MVP Scope Control
Priority: P0
Estimate: 2-3 days
Stakeholder approval: approved by project owner on 2026-07-06

## Decision

The MVP supports one materials-science domain:

**Lithium-ion battery electrode/cell performance papers with clear methodology and reported electrochemical performance results.**

The product demo path is:

1. Upload one supported battery materials paper PDF.
2. Parse the paper and identify methods, materials, cell setup, cycling protocol, and reported results.
3. Extract a structured Experiment IR with provenance, confidence, units, and missing assumptions.
4. Route the experiment into the battery simulation template.
5. Run PyBaMM when sufficient parameters exist, otherwise run a clearly labeled fallback simulation.
6. Compare simulated output against the paper-reported result and produce a replication score.
7. Let the user change key parameters in an interactive sandbox.
8. Rerun the simulation and compare the modified scenario against the paper baseline.

## Primary Experiment Class

The first supported experiment class is:

**Battery cell performance under electrochemical cycling.**

The system reconstructs the experiment at the cell or electrode level, not at the atomistic material-discovery level. The MVP is successful if it can extract enough information to create a defensible simulation-ready representation, explain what is missing, and let the user explore parameter changes.

## Supported Result Types

The MVP should prioritize these result types:

1. Discharge or charge capacity, including `mAh/g`, `mAh/cm2`, or equivalent normalized capacity.
2. Voltage profile or voltage/discharge curve over time, capacity, or state of charge.
3. Capacity retention across cycles, including cycle number and percentage retention.
4. Current density or C-rate dependent performance.
5. Temperature-dependent performance when the paper reports cycling temperature or thermal conditions.

## Supported Input Conditions

A paper is supported when it includes most of the following:

1. Battery chemistry or active material identity.
2. Electrode composition or loading information.
3. Cell format or assembly context, such as coin cell, half cell, full cell, or pouch cell.
4. Electrolyte and separator details when relevant to the reported result.
5. Cycling protocol, including current density or C-rate, voltage window, cycle count, and temperature when available.
6. At least one reported quantitative electrochemical performance result.

Missing details are allowed only when they can be represented as explicit missing values, bounded assumptions, or fallback-simulation inputs. The system must not silently invent paper facts.

## Explicitly Unsupported In MVP

The MVP must reject or mark unsupported:

1. Non-battery materials-science papers.
2. Synthesis-only battery papers with no quantitative electrochemical performance result.
3. Papers that require full DFT, ab initio, molecular dynamics, or production LAMMPS workflows to reproduce the main result.
4. Papers focused on crystal structure generation, phase stability prediction, or atomistic property prediction as the primary result.
5. Wet-lab protocol execution, robotic lab automation, equipment control, or autonomous experiment execution.
6. Papers where the reported result lacks units, measurement context, and enough surrounding method detail to define even a fallback simulation target.
7. Multi-domain papers where battery performance is incidental and not the main experimental result.

## Demo Scenario

Demo name: **Paper to Battery Sandbox**

Demo input:

- One lithium-ion battery paper PDF with a clear electrochemical cycling experiment.
- The paper should include cell chemistry, electrode details, cycling current or C-rate, voltage window, and a reported capacity or voltage curve.

Expected demo output:

- Paper record with upload and parse status.
- Classified paper sections for methodology, materials, cell assembly, electrochemical measurements, and results.
- Experiment IR containing materials, components, process steps, measurements, reported results, assumptions, and missing parameters.
- Simulation route of `battery_cell_performance`.
- PyBaMM simulation output, or fallback simulation output if the paper lacks required parameters.
- Replication score comparing paper-reported and simulated results.
- Interactive parameter controls for at least three parameters.
- Before/after comparison between the paper baseline and a modified scenario.

Suggested editable parameters for the demo:

1. Temperature.
2. C-rate or current density.
3. Electrode loading or active-material fraction.
4. Voltage window, where supported by the simulation template.
5. Cycle count for retention-style results.

## One-Page Demo Script

1. **Upload**
   The user uploads a battery materials paper PDF. The system creates a paper record, stores the raw PDF, and shows parse status.

2. **Extract**
   The system identifies methodology, materials, cell assembly, electrochemical measurement, and results sections. It extracts a structured Experiment IR and displays source provenance for key values.

3. **Validate**
   The system highlights known, missing, assumed, and unsupported fields. If the paper is too incomplete, the user sees a clear unsupported-paper message.

4. **Simulate**
   The system routes the experiment to the battery template and runs PyBaMM when enough parameters are available. If not, it runs a clearly labeled fallback simulation with explicit assumptions.

5. **Compare**
   The system compares simulated output with the reported paper result. It displays reported value, simulated value, unit, error, confidence, and replication status.

6. **Modify**
   The user changes at least three editable parameters in the sandbox. The UI preserves the original paper values while showing the modified scenario.

7. **Rerun**
   The system validates the parameter overrides, runs a new simulation, and stores the modified scenario.

8. **Review**
   The user compares paper baseline, replicated baseline, and modified scenario. The system explains which values came from the paper, which were assumed, and which were user edits.

## End-To-End Acceptance Test

Given a supported lithium-ion battery performance paper:

1. The user can upload the PDF.
2. The system extracts methodology, materials, cell setup, cycling protocol, and at least one quantitative reported result.
3. The system creates a valid Experiment IR.
4. Every key extracted value has provenance, confidence, unit state, and field state.
5. Missing values are visible as missing or assumed, not hallucinated.
6. The system creates a battery simulation input.
7. The system runs PyBaMM or a clearly labeled fallback simulation.
8. The system returns a replication score.
9. The user can edit at least three parameters and rerun the simulation.
10. The UI can compare original paper values, replicated baseline output, and modified scenario output.

Given an unsupported paper:

1. The system explains why the paper is unsupported.
2. The system does not force the paper into the battery simulation template.
3. The system preserves extracted metadata and sections where available for user inspection.

## Downstream Ticket References

Later MVP tickets should reference this decision as the domain boundary:

- DAPT-MVP-002 uses this domain to select golden benchmark papers.
- DAPT-MVP-006 uses this domain to classify battery-specific methods and results sections.
- DAPT-MVP-007 uses this domain to shape the first Experiment IR examples.
- DAPT-MVP-012 uses this domain to define the battery experiment template.
- DAPT-MVP-014 uses this domain to scope the PyBaMM adapter.
- DAPT-MVP-018 uses this domain to define editable sandbox parameters.
- DAPT-MVP-019 and DAPT-MVP-020 use this domain for the virtual experiment scene.

## Completion Checklist

- [x] MVP domain is documented.
- [x] One primary experiment class is selected.
- [x] Supported result types are defined.
- [x] Unsupported paper boundaries are explicit.
- [x] One end-to-end demo scenario is written.
- [x] Later MVP tickets can reference this domain decision.
- [x] Stakeholder approval recorded.
