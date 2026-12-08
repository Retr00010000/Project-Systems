# One-Pass SIC/XE Assembler

Python 3 implementation of the One-Pass Modified SIC/XE Assembler, including the bonus graphical interface.

## Requirements

- Python 3.9+ (uses only standard library modules, including `tkinter` for the GUI).

## Project Files

- `main.py` — Command-line and GUI entry point.
- `sicxe/models.py` — Data structures for parsed lines, tables, records, and trace snapshots.
- `sicxe/parser_rearranger.py` — Opcode/register tables, source parser, and pre-assembly source rearrangement.
- `sicxe/tables_encoder.py` — `LOCCTR`, `SYMTAB`, `LITTAB`, encoding for formats 1–6, and error checks.
- `sicxe/one_pass_engine.py` — One-pass assembly loop, forward references, literal pools, and `H/T/E` records with relocation masks.
- `sicxe/trace_reporter.py` — Rearrangement, object, and trace file writer.
- `sicxe/gui_app.py` — Bonus graphical interface replacing the static trace file.

## How to Run

### 1. Generate Output Files (CLI)

Run from the project folder:

```bash
python main.py TESTFW.txt
```

This generates:
- `TESTFW_student_rearranged.txt`
- `TESTFW_student_obj.txt`
- `TESTFW_student_trace.txt`

### 2. Run the Graphical Interface (Bonus)

```bash
python main.py --gui TESTFW.txt
```

Use the step buttons (`First`, `Prev`, `Play`, `Next`, `Last`) or slider to step through every line of the rearranged source and inspect `LOCCTR`, object code, `SYMTAB`, `LITTAB`, `H/T/E` records, rearrangement decisions, and errors.
