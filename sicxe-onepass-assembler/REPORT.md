# Submission Report: One-Pass SIC/XE Assembler

## 1. Overview

This project implements a one-pass assemble-and-load SIC/XE assembler in Python 3 using only the Python standard library. It rearranges eligible variable definitions before assembly, assembles the rearranged source in a single pass across all six instruction formats (`1`–`6`), resolves forward references and literal pools using correction `T` records, computes 12-bit half-byte relocation masks, writes the trace and object files, and provides a bonus `tkinter` graphical interface.

## 2. Module Structure

1. **`sicxe/parser_rearranger.py` (Opcode Table, Parser, & Source Rearrangement)**
   - Defines the modified SIC/XE `OPTAB` (standard table without `SIO`, `HIO`, `TIO`, plus `ADDK=F8` and `SUBK=F9`) and registers.
   - Parses labels, prefixes (`+`, `&`), mnemonics, operands, and comments.
   - Moves labeled `RESW`, `RESB`, `WORD` (decimal constant), and `BYTE` definitions right after `START` in their original relative order, while leaving `WORD <label>` and unlabeled data in place.
   - Simulates `LOCCTR` before and after each move to ensure no Format 3 instruction changes its PC-relative range (`-2048` to `2047`), recording which instruction prevented any unmoved variable.

2. **`sicxe/tables_encoder.py` (Tables, Instruction Encoding, & Error Handling)**
   - Maintains `LOCCTR`, `SYMTAB` (name, address, defined flag, pending reference list), and `LITTAB` (literal text, length, address, placed flag, pending reference list).
   - Encodes Formats 1, 2, 3 (`b=0`, at least one of `n` or `i` set), 4 (`+`, `e=1`), 5 (`ADDK`/`SUBK` on `A, X, L, B, S, T` with constant `0..255`), and 6 (`&`, `n=i=0`, 16-bit direct address `0000..FFFF`), as well as `WORD` and `BYTE`.
   - Validates duplicate labels, unknown instructions, bad operands, out-of-range Format 3 displacements, Format 5 register/constant errors, Format 6 range and `,X`/`#`/`@`/prefix errors, prefixes on Formats 1/2/5, and odd hex digits in `X'...'`. Statements with errors generate no code while still advancing `LOCCTR` by their expected byte size.

3. **`sicxe/one_pass_engine.py` (Forward References, Literals, & Object Records)**
   - **Forward References:** Writes dummy zeros (`p=1` for Format 3, `e=1` for Format 4, `n=i=0` for Format 6, `000000` for `WORD <label>`) with relocation bit `0` and appends references in FIFO order. When a symbol is defined, flushes the open `T` record and writes one full-instruction (or full 3-byte `WORD`) correction `T` record per reference. Flags any symbol still undefined at `END`.
   - **Literals:** Deduplicates `=C'...'` and `=X'...'` literals in order of first use. At `LTORG` and `END`, writes literal bytes (`mask = 000`), flushes the `T` record, and emits correction `T` records in pool and reference order. References after placement assemble as backward references.
   - **Object Records & Relocation Masks:** Writes `H`, `T`, and `E` records (`E` uses the `END` operand address, or the first executable instruction if `END` has no operand). Cuts `T` records at 30 bytes, across reserved/skipped memory gaps, before correction records, and immediately after any item needing relocation. Sets the 3-hex half-byte mask aligned to the end of the `T` record: `01F` (Format 4 address), `00F` (Format 6 address), `03F` (`WORD` address), and `000` otherwise.

4. **`sicxe/trace_reporter.py` & `sicxe/gui_app.py` (Trace Output & Bonus GUI)**
   - Outputs `TESTFW_student_rearranged.txt`, `TESTFW_student_obj.txt`, and `TESTFW_student_trace.txt` (rearrangement report at the top, followed by per-line `LOCCTR`, object code, `SYMTAB`, `LITTAB`, and `H/T/E` records with open `T` marked `[OPEN]` and `H` length `000000` until `END`).
   - Provides the bonus graphical interface (`python main.py --gui TESTFW.txt`) to step through each line interactively.
