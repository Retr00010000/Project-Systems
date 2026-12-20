# One-Pass SIC/XE Assembler: Project Report

## 1. Overview

This project is an assembler for a modified SIC/XE machine, written in Python 3 using only the standard library. An assembler translates assembly language into the machine code that a loader places in memory. This one is a **one-pass** assembler: it reads the program only once, from top to bottom, and fills in missing addresses later, in the assemble-and-load style studied in class.

The work happens in three stages:

- **Rearrange.** Before assembling, variable definitions are moved to the top of the program, so fewer instructions refer to names that have not been seen yet.
- **Assemble once.** The rearranged program is read line by line and each line becomes machine code straight away. When a name is not known yet, zeros are written as a placeholder and corrected as soon as the name is defined.
- **Report.** The program writes the rearranged source, the object program (H, T and E records) and a trace that shows the state after every line. A graphical interface shows the same trace step by step.

## 2. How to Run

Only Python 3.9 or newer is needed; nothing else has to be installed. From the project folder:

- `python main.py TESTFW.txt` assembles the test program and writes the three output files next to it.
- `python main.py --gui TESTFW.txt` opens the graphical interface instead.

## 3. The Project Files

The code is split into small files, and each one handles one part of the assignment. The sections below explain what each file does and which requirement (R1 to R8) it covers.

### main.py: the starting point

This is the file you run. It reads the source file, hands it to the assembler and saves the three output files. With `--gui` it opens the graphical window instead. Errors are printed on the console together with their line numbers.

### sicxe/models.py: the building blocks

This file describes the pieces of information the assembler keeps track of, like blank forms that the other files fill in. It does no work of its own, but it gives every other file the same vocabulary:

- a source line, split into label, prefix (`+` or `&`), instruction, operand and comment;
- a symbol table entry: name, address, defined or not, and the list of instructions waiting for it;
- a literal table entry: text, length, address, placed or not, and its waiting list;
- a forward reference: which instruction is waiting, where it is, and in which format;
- a T record, and a snapshot of everything after one line (used by the trace and the interface).

### sicxe/parser_rearranger.py: reading and rearranging (R1)

This file holds the instruction table: the standard SIC/XE set without SIO, HIO and TIO, plus the two new instructions ADDK (F8) and SUBK (F9). It reads every line and splits it into its fields, following the layout of TESTFW.txt.

It then rearranges the source before any code is produced. The rules it follows are:

- START stays first and END stays last. Instructions and LTORG keep their original order.
- Labelled RESW, RESB, BYTE and WORD (with a number) are moved to just after START, in their original order.
- A WORD whose operand is a label is not moved, because that could turn a backward reference into a forward one. Unlabelled data also stays where it is.
- Before a move is accepted, the addresses are worked out for the old and the new layout. If a format 3 instruction could reach the variable before the move but would be too far away after it (outside −2048 to 2047), the variable stays and that instruction is recorded as the reason.

### sicxe/tables_encoder.py: tables and machine code (R2, R3, R8)

This file keeps the three tables from class: the location counter (LOCCTR), the symbol table (SYMTAB) and the literal table. It also turns each statement into machine code. All six formats are supported:

| Format | Written as | Size | What it holds |
|---|---|---|---|
| 1 | NORM | 1 byte | The opcode only. |
| 2 | CLEAR X | 2 bytes | Opcode and two registers. |
| 3 | LDA LENGTH | 3 bytes | Opcode, flags and a distance from the next instruction (PC-relative). |
| 4 | +JSUB RDREC | 4 bytes | Opcode, flags and the full 20-bit address. |
| 5 | ADDK X,5 | 3 bytes | Opcode, register and a constant from 0 to 255. ADDK X,5 gives F8 10 05. |
| 6 | &LDA RESULT | 3 bytes | Opcode with n = i = 0 and a 16-bit address. With RESULT at 1000 it gives 00 10 00. |

The same file checks every line for the errors listed in R8: duplicate labels, unknown instructions, bad operands, format 3 targets out of range, a bad register or constant in format 5, a format 6 address above FFFF or with `,X`, `#` or `@`, a prefix on format 1, 2 or 5, and an odd number of hex digits in X'...'. A line with an error produces no code, but LOCCTR still moves forward by its normal size, so the addresses of later lines do not change.

### sicxe/one_pass_engine.py: the one-pass assembler (R4, R5, R6)

This is the heart of the project. It walks through the rearranged program exactly once and builds the object program as it goes.

- **Forward references (R4).** When an instruction uses a name that is not defined yet, it is written with zeros in place of the address (the opcode and flags are kept) and added to that name's waiting list. When the label is reached, its address is recorded, the current T record is closed, and one correction T record is written for each waiting instruction, oldest first. The loader simply overwrites the zeros.
- **Literals (R5).** `=C'...'` and `=X'...'` literals are collected in order of first use, and identical literals share one entry. At LTORG or END the pool bytes are written, followed by the corrections for every instruction that used them. A literal used after its pool is placed is an ordinary backward reference.
- **Object records (R6).** H holds the program name, start address and length. E holds the entry point: the address of the END operand, or the first instruction if END has none.
- **Cutting T records.** A T record is closed when it is full, when RESW or RESB leaves a gap, before correction records, and right after any item that holds a final address.
- **Relocation mask.** Each T record has a 3-digit mask counted in half-bytes from the end of the record. It marks the digits the loader must change if the program is loaded elsewhere: 01F for a format 4 address, 00F for format 6, 03F for a WORD holding an address, and 000 otherwise.
- **At END,** any name that is still undefined is reported as an error.

### sicxe/trace_reporter.py: the output files (R7)

This file writes the three required files. The trace begins with the rearrangement report and then shows, for every line of the rearranged source:

- the line number, LOCCTR and the statement, with the object code produced;
- the full symbol table and literal table, including waiting references;
- every H and T record produced so far, with the open T record marked [OPEN], and the E record at END. The H length is shown as 000000 until END.

### sicxe/gui_app.py: graphical interface

A window that replaces reading the trace file. You can step through the program line by line with First, Prev, Play, Next and Last, or with a slider. Side panels show the object records, the two tables, the rearrangement decisions and any errors. Another file can be opened, edited and assembled, and the outputs can be saved from the window.

### Deliverable files

| File | Contents |
|---|---|
| TESTFW.txt | The test program given with the assignment. |
| TESTFW_student_rearranged.txt | The source after rearrangement (R1). |
| TESTFW_student_obj.txt | The object program: H, T and E records (R6). |
| TESTFW_student_trace.txt | The rearrangement report and the line-by-line trace (R7). |
| README.md | How to run the assembler. |
| REPORT.md | This report. |

## 4. Requirements Checklist

| Requirement | Where it is handled |
|---|---|
| R1  Source rearrangement | parser_rearranger.py |
| R2  LOCCTR, SYMTAB, literal table | tables_encoder.py |
| R3  Encoding of all six formats and data | tables_encoder.py |
| R4  Forward references and corrections | one_pass_engine.py |
| R5  Literals and literal pools | one_pass_engine.py |
| R6  H, T, E records and relocation mask | one_pass_engine.py |
| R7  Trace | trace_reporter.py |
| R8  Errors | tables_encoder.py, one_pass_engine.py |
| Graphical interface | gui_app.py |

## 5. Results for TESTFW.txt

The test program assembles with no errors. It starts at address 001000, is 854 hex (2132) bytes long, and its entry point is 00100B, the address of FIRST after the variables were moved above it.

Rearrangement decisions:

| Variable | Result | Reason |
|---|---|---|
| RESULT, RETADR, LENGTH, TAG | Moved | Moved to just after START; no instruction was pushed out of range. |
| HANDLER | Not moved | It is a WORD whose operand is a label (WRREC). |
| BUFFER | Not moved | STCH BUFFER,X (line 36) would go out of range: −2031 would become −2092. |
| LATEVAR | Not moved | TD LATEVAR (line 45) would go out of range: 9 would become −2111. |

Two records from the object program show the main ideas at work:

- `+JSUB RDREC` comes before RDREC is defined, so it is first written as 4B100000 with mask 000. When RDREC is reached, the correction `T 00101D 04 01F 4B101822` fills in the address, and its mask 01F tells the loader which digits to relocate.
- `&LDA RESULT` refers to a variable that was already moved to the top, so it is written directly as 001000. Its T record ends right after it with mask 00F, marking the 4-digit format 6 address.
