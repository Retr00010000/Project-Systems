import sys
from typing import List, Optional

from .models import (
    AssemblyOutput,
    InstrCategory,
    ParsedLine,
    RearrangementResult,
    TRecord,
    TraceSnapshot,
)
from .parser_rearranger import ParserRearranger
from .tables_encoder import TablesAndEncoder

MAX_T_RECORD_BYTES = 30


class OnePassAssembler:
    def __init__(self, print_errors_to_console: bool = True) -> None:
        self.print_errors_to_console = print_errors_to_console
        self.encoder = TablesAndEncoder()
        self.program_name: str = "      "
        self.start_addr: int = 0
        self.has_started: bool = False
        self.first_exec_addr: Optional[int] = None
        self.entry_addr: int = 0
        self.program_length: int = 0
        self.h_record_current: str = ""
        self.closed_t_records: List[TRecord] = []
        self.open_t: Optional[TRecord] = None
        self.e_record_final: str = ""
        self.has_seen_end: bool = False
        self.trace: List[TraceSnapshot] = []
        self.all_errors: List[str] = []

    def assemble_text(self, source_text: str) -> AssemblyOutput:
        original_lines = ParserRearranger.parse_source(source_text)
        rearrangement = ParserRearranger.rearrange_source(original_lines)
        return self.assemble_rearranged(rearrangement)

    def assemble_rearranged(self, rearrangement: RearrangementResult) -> AssemblyOutput:
        self._reset_state()

        for line in rearrangement.rearranged_lines:
            self._process_line(line)
            if self.has_seen_end:
                break

        if not self.has_seen_end and rearrangement.rearranged_lines:
            last_no = rearrangement.rearranged_lines[-1].rearranged_line_no
            errs: List[str] = []
            notes: List[str] = []
            self._record_error(last_no, "missing END directive", errs)
            self._finalize_at_end(ParsedLine(last_no, last_no, "END", mnemonic="END"), errs, notes)

        return AssemblyOutput(
            rearrangement=rearrangement,
            program_name=self.program_name,
            start_addr=self.start_addr,
            program_length=self.program_length,
            entry_addr=self.entry_addr,
            h_record_final=self.h_record_current,
            final_t_records=list(self.closed_t_records),
            e_record_final=self.e_record_final,
            trace=list(self.trace),
            all_errors=list(self.all_errors),
        )

    def _reset_state(self) -> None:
        self.encoder = TablesAndEncoder()
        self.program_name = "      "
        self.start_addr = 0
        self.has_started = False
        self.first_exec_addr = None
        self.entry_addr = 0
        self.program_length = 0
        self.h_record_current = ""
        self.closed_t_records = []
        self.open_t = None
        self.e_record_final = ""
        self.has_seen_end = False
        self.trace = []
        self.all_errors = []

    def _ensure_header_initialized(self) -> None:
        if not self.has_started:
            self.has_started = True
            self.program_name = "      "
            self.start_addr = 0
            self.encoder.locctr = 0
            self.h_record_current = f"H {self.program_name} {self.start_addr:06X} 000000"

    def _flush_open_t(self) -> None:
        if self.open_t is not None:
            if self.open_t.byte_length > 0:
                self.open_t.is_open = False
                self.closed_t_records.append(self.open_t)
            self.open_t = None

    def _append_object_bytes(self, addr: int, hex_code: str, reloc_mask: int) -> None:
        if not hex_code:
            return

        total_bytes = len(hex_code) // 2
        if total_bytes > MAX_T_RECORD_BYTES and reloc_mask == 0x000:
            offset = 0
            while offset < total_bytes:
                chunk = min(MAX_T_RECORD_BYTES, total_bytes - offset)
                self._append_object_bytes(addr + offset, hex_code[offset * 2 : (offset + chunk) * 2], 0x000)
                offset += chunk
            return

        if self.open_t is not None:
            expected_next = self.open_t.start_addr + self.open_t.byte_length
            if addr != expected_next or (self.open_t.byte_length + total_bytes > MAX_T_RECORD_BYTES):
                self._flush_open_t()

        if self.open_t is None:
            self.open_t = TRecord(start_addr=addr, is_open=True)

        self.open_t.object_items.append(hex_code)
        self.open_t.byte_length += total_bytes

        # Cut T record right after any relocatable item
        if reloc_mask != 0x000:
            self.open_t.mask = reloc_mask
            self._flush_open_t()

    def _snapshot_t_records(self) -> List[TRecord]:
        snapped = [
            TRecord(t.start_addr, t.byte_length, t.mask, list(t.object_items), False, t.is_correction)
            for t in self.closed_t_records
        ]
        if self.open_t is not None and self.open_t.byte_length > 0:
            snapped.append(
                TRecord(
                    self.open_t.start_addr,
                    self.open_t.byte_length,
                    self.open_t.mask,
                    list(self.open_t.object_items),
                    True,
                    False,
                )
            )
        return snapped

    def _record_error(self, line_no: int, message: str, line_errors: List[str]) -> None:
        formatted = f"Line {line_no}: ERROR - {message}"
        line_errors.append(formatted)
        self.all_errors.append(formatted)
        if self.print_errors_to_console:
            print(formatted, file=sys.stderr)

    def _define_label_and_emit_corrections(
        self,
        label_name: str,
        addr: int,
        line_no: int,
        line_errors: List[str],
        line_notes: List[str],
    ) -> bool:
        sym_entry, dup_err = self.encoder.define_symbol(label_name, addr)
        if dup_err is not None or sym_entry is None:
            self._record_error(line_no, dup_err or f"duplicate label '{label_name}'", line_errors)
            return True

        if sym_entry.pending_refs:
            # Flush open T record before emitting correction records
            self._flush_open_t()
            refs = list(sym_entry.pending_refs)
            sym_entry.pending_refs.clear()

            for ref in refs:
                corr_hex, corr_mask, corr_err = self.encoder.encode_correction(ref, addr)
                if corr_err is not None or corr_hex is None:
                    self._record_error(line_no, corr_err or "correction error", line_errors)
                else:
                    corr_t = TRecord(
                        start_addr=ref.instr_addr,
                        byte_length=len(corr_hex) // 2,
                        mask=corr_mask,
                        object_items=[corr_hex],
                        is_open=False,
                        is_correction=True,
                    )
                    self.closed_t_records.append(corr_t)
                    line_notes.append(f"Correction for '{label_name}': {corr_t.format_record()}")
        return False

    def _place_literal_pool(
        self,
        line_no: int,
        line_errors: List[str],
        line_notes: List[str],
    ) -> str:
        unplaced = self.encoder.unplaced_literals()
        if not unplaced:
            return ""

        pool_hex_parts: List[str] = []
        for lit in unplaced:
            lit.address = self.encoder.locctr
            lit.placed = True
            self._append_object_bytes(lit.address, lit.hex_bytes, 0x000)
            self.encoder.locctr += lit.length
            pool_hex_parts.append(lit.hex_bytes)
            line_notes.append(f"Placed {lit.text} at {lit.address:06X}")

        self._flush_open_t()

        for lit in unplaced:
            refs = list(lit.pending_refs)
            lit.pending_refs.clear()
            for ref in refs:
                corr_hex, corr_mask, corr_err = self.encoder.encode_correction(ref, lit.address)
                if corr_err is not None or corr_hex is None:
                    self._record_error(line_no, corr_err or "literal correction error", line_errors)
                else:
                    corr_t = TRecord(
                        start_addr=ref.instr_addr,
                        byte_length=len(corr_hex) // 2,
                        mask=corr_mask,
                        object_items=[corr_hex],
                        is_open=False,
                        is_correction=True,
                    )
                    self.closed_t_records.append(corr_t)
                    line_notes.append(f"Correction for {lit.text}: {corr_t.format_record()}")

        return " ".join(pool_hex_parts)

    def _process_line(self, line: ParsedLine) -> None:
        line_no = line.rearranged_line_no
        addr_before = self.encoder.locctr
        line_errors: List[str] = []
        line_notes: List[str] = []

        if line.is_comment_or_blank:
            self.trace.append(
                TraceSnapshot(
                    line_no=line_no,
                    orig_line_no=line.original_line_no,
                    line_addr=addr_before,
                    next_locctr=self.encoder.locctr,
                    is_comment=True,
                    statement=line.raw_line,
                    h_record=self.h_record_current,
                    t_records=self._snapshot_t_records(),
                    symtab=self.encoder.snapshot_symtab(),
                    littab=self.encoder.snapshot_littab(),
                )
            )
            return

        if line.mnemonic == "START" and not self.has_started:
            self.has_started = True
            if line.parse_error:
                self._record_error(line_no, line.parse_error, line_errors)
            if line.prefix or line.has_invalid_prefix:
                p = line.bad_prefix_str if line.has_invalid_prefix else line.prefix
                self._record_error(line_no, f"prefix '{p}' not allowed on START", line_errors)

            if line.operand:
                parsed_start = ParserRearranger.parse_hex_uint(line.operand)
                if parsed_start is None:
                    self._record_error(line_no, f"bad operand '{line.operand}' on START", line_errors)
                    self.start_addr = 0
                else:
                    self.start_addr = parsed_start
            else:
                self.start_addr = 0

            self.program_name = (line.label[:6]).ljust(6)
            self.encoder.locctr = self.start_addr
            self.h_record_current = f"H {self.program_name} {self.start_addr:06X} 000000"

            self.trace.append(
                TraceSnapshot(
                    line_no=line_no,
                    orig_line_no=line.original_line_no,
                    line_addr=self.start_addr,
                    next_locctr=self.encoder.locctr,
                    is_comment=False,
                    statement=line.raw_line,
                    errors=line_errors,
                    notes=line_notes,
                    h_record=self.h_record_current,
                    t_records=self._snapshot_t_records(),
                    symtab=self.encoder.snapshot_symtab(),
                    littab=self.encoder.snapshot_littab(),
                )
            )
            return

        self._ensure_header_initialized()
        addr_before = self.encoder.locctr

        if line.mnemonic == "END":
            self.has_seen_end = True
            pool_code = self._finalize_at_end(line, line_errors, line_notes)
            self.trace.append(
                TraceSnapshot(
                    line_no=line_no,
                    orig_line_no=line.original_line_no,
                    line_addr=addr_before,
                    next_locctr=self.encoder.locctr,
                    is_comment=False,
                    statement=line.raw_line,
                    object_code=pool_code,
                    errors=line_errors,
                    notes=line_notes,
                    h_record=self.h_record_current,
                    t_records=self._snapshot_t_records(),
                    has_e_record=True,
                    e_record=self.e_record_final,
                    symtab=self.encoder.snapshot_symtab(),
                    littab=self.encoder.snapshot_littab(),
                )
            )
            return

        has_dup_label = False
        if line.label and not line.parse_error:
            has_dup_label = self._define_label_and_emit_corrections(
                line.label,
                addr_before,
                line_no,
                line_errors,
                line_notes,
            )

        if line.mnemonic == "LTORG":
            if line.prefix or line.has_invalid_prefix:
                p = line.bad_prefix_str if line.has_invalid_prefix else line.prefix
                self._record_error(line_no, f"prefix '{p}' not allowed on LTORG", line_errors)
            if line.operand:
                self._record_error(line_no, f"bad operand '{line.operand}'", line_errors)

            pool_code = ""
            if not line_errors:
                pool_code = self._place_literal_pool(line_no, line_errors, line_notes)

            self.trace.append(
                TraceSnapshot(
                    line_no=line_no,
                    orig_line_no=line.original_line_no,
                    line_addr=addr_before,
                    next_locctr=self.encoder.locctr,
                    is_comment=False,
                    statement=line.raw_line,
                    object_code=pool_code,
                    errors=line_errors,
                    notes=line_notes,
                    h_record=self.h_record_current,
                    t_records=self._snapshot_t_records(),
                    symtab=self.encoder.snapshot_symtab(),
                    littab=self.encoder.snapshot_littab(),
                )
            )
            return

        optab_entry = ParserRearranger.lookup_optab(line.mnemonic)
        if self.first_exec_addr is None and optab_entry is not None:
            if optab_entry.category in (
                InstrCategory.FORMAT_1,
                InstrCategory.FORMAT_2,
                InstrCategory.FORMAT_3_4_6,
                InstrCategory.FORMAT_5,
            ):
                self.first_exec_addr = addr_before

        if has_dup_label:
            expected_size = ParserRearranger.estimate_statement_byte_size(line)
            if expected_size > 0:
                self._flush_open_t()
            self.encoder.locctr += expected_size
            self.trace.append(
                TraceSnapshot(
                    line_no=line_no,
                    orig_line_no=line.original_line_no,
                    line_addr=addr_before,
                    next_locctr=self.encoder.locctr,
                    is_comment=False,
                    statement=line.raw_line,
                    errors=line_errors,
                    notes=line_notes,
                    h_record=self.h_record_current,
                    t_records=self._snapshot_t_records(),
                    symtab=self.encoder.snapshot_symtab(),
                    littab=self.encoder.snapshot_littab(),
                )
            )
            return

        encoded = self.encoder.encode_statement(line, addr_before)
        if encoded.error is not None:
            self._record_error(line_no, encoded.error, line_errors)
            if encoded.byte_size > 0 or encoded.flushes_open_t:
                self._flush_open_t()
            self.encoder.locctr += encoded.byte_size
            produced_code = ""
            item_mask = 0x000
        else:
            if encoded.flushes_open_t:
                self._flush_open_t()
            if encoded.hex_code:
                self._append_object_bytes(addr_before, encoded.hex_code, encoded.reloc_mask)
            self.encoder.locctr += encoded.byte_size
            produced_code = encoded.hex_code
            item_mask = encoded.reloc_mask

        self.trace.append(
            TraceSnapshot(
                line_no=line_no,
                orig_line_no=line.original_line_no,
                line_addr=addr_before,
                next_locctr=self.encoder.locctr,
                is_comment=False,
                statement=line.raw_line,
                object_code=produced_code,
                reloc_mask=item_mask,
                errors=line_errors,
                notes=line_notes,
                h_record=self.h_record_current,
                t_records=self._snapshot_t_records(),
                symtab=self.encoder.snapshot_symtab(),
                littab=self.encoder.snapshot_littab(),
            )
        )

    def _finalize_at_end(
        self,
        line: ParsedLine,
        line_errors: List[str],
        line_notes: List[str],
    ) -> str:
        line_no = line.rearranged_line_no

        if line.parse_error:
            self._record_error(line_no, line.parse_error, line_errors)
        if line.prefix or line.has_invalid_prefix:
            p = line.bad_prefix_str if line.has_invalid_prefix else line.prefix
            self._record_error(line_no, f"prefix '{p}' not allowed on END", line_errors)

        if line.label and not line.parse_error:
            self._define_label_and_emit_corrections(
                line.label,
                self.encoder.locctr,
                line_no,
                line_errors,
                line_notes,
            )

        pool_code = self._place_literal_pool(line_no, line_errors, line_notes)
        self._flush_open_t()

        for sym in self.encoder.symtab.values():
            if not sym.defined:
                ref_lines = ", ".join(str(r.rearranged_line_no) for r in sym.pending_refs)
                self._record_error(
                    line_no,
                    f"undefined symbol '{sym.name}' at END (lines: {ref_lines})",
                    line_errors,
                )

        fallback_entry = self.first_exec_addr if self.first_exec_addr is not None else self.start_addr
        if line.operand:
            end_sym_name = line.operand.strip().upper()
            if not ParserRearranger.is_valid_symbol_name(end_sym_name):
                self._record_error(line_no, f"bad operand '{line.operand}' on END", line_errors)
                self.entry_addr = fallback_entry
            else:
                sym = self.encoder.lookup_symbol(end_sym_name)
                if sym is None or not sym.defined:
                    self._record_error(line_no, f"undefined symbol '{end_sym_name}' at END", line_errors)
                    self.entry_addr = fallback_entry
                else:
                    self.entry_addr = sym.address
        else:
            self.entry_addr = fallback_entry

        self.program_length = self.encoder.locctr - self.start_addr
        self.h_record_current = f"H {self.program_name} {self.start_addr:06X} {self.program_length:06X}"
        self.e_record_final = f"E {self.entry_addr:06X}"
        return pool_code
