from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from .models import (
    Fmt2Pattern,
    ForwardRef,
    InstrCategory,
    LitEntry,
    OptabEntry,
    ParsedLine,
    RefKind,
    SymEntry,
)
from .parser_rearranger import FMT5_ALLOWED_REGISTERS, REGISTERS, ParserRearranger


@dataclass
class EncodedStatement:
    byte_size: int = 0
    hex_code: str = ""
    reloc_mask: int = 0x000
    flushes_open_t: bool = False
    error: Optional[str] = None


class TablesAndEncoder:
    def __init__(self) -> None:
        self.locctr: int = 0
        self.symtab: Dict[str, SymEntry] = {}
        self.littab: Dict[str, LitEntry] = {}

    def get_or_create_undefined_symbol(self, name: str) -> SymEntry:
        key = name.upper()
        if key not in self.symtab:
            self.symtab[key] = SymEntry(name=key, address=0, defined=False)
        return self.symtab[key]

    def lookup_symbol(self, name: str) -> Optional[SymEntry]:
        return self.symtab.get(name.upper())

    def define_symbol(self, name: str, address: int) -> Tuple[Optional[SymEntry], Optional[str]]:
        key = name.upper()
        existing = self.symtab.get(key)
        if existing is not None and existing.defined:
            return None, f"duplicate label '{key}'"
        if existing is None:
            entry = SymEntry(name=key, address=address, defined=True)
            self.symtab[key] = entry
            return entry, None
        existing.address = address
        existing.defined = True
        return existing, None

    def get_or_create_literal(self, canon_text: str, hex_bytes: str) -> LitEntry:
        if canon_text not in self.littab:
            self.littab[canon_text] = LitEntry(
                text=canon_text,
                hex_bytes=hex_bytes,
                length=len(hex_bytes) // 2,
                address=0,
                placed=False,
            )
        return self.littab[canon_text]

    def unplaced_literals(self) -> List[LitEntry]:
        return [lit for lit in self.littab.values() if not lit.placed]

    def snapshot_symtab(self) -> List[SymEntry]:
        return [
            SymEntry(s.name, s.address, s.defined, list(s.pending_refs))
            for s in self.symtab.values()
        ]

    def snapshot_littab(self) -> List[LitEntry]:
        return [
            LitEntry(l.text, l.hex_bytes, l.length, l.address, l.placed, list(l.pending_refs))
            for l in self.littab.values()
        ]

    @staticmethod
    def pack_format3(opcode: int, n: bool, i: bool, x: bool, b: bool, p: bool, disp12: int) -> str:
        byte0 = (opcode & 0xFC) | (0x02 if n else 0) | (0x01 if i else 0)
        nib2 = (0x08 if x else 0) | (0x04 if b else 0) | (0x02 if p else 0)
        return f"{byte0:02X}{nib2:X}{disp12 & 0xFFF:03X}"

    @staticmethod
    def pack_format4(opcode: int, n: bool, i: bool, x: bool, addr20: int) -> str:
        byte0 = (opcode & 0xFC) | (0x02 if n else 0) | (0x01 if i else 0)
        nib2 = (0x08 if x else 0) | 0x01
        return f"{byte0:02X}{nib2:X}{addr20 & 0xFFFFF:05X}"

    @staticmethod
    def pack_format5(opcode: int, reg_num: int, const8: int) -> str:
        return f"{opcode & 0xFF:02X}{reg_num & 0xF:X}0{const8 & 0xFF:02X}"

    @staticmethod
    def pack_format6(opcode: int, addr16: int) -> str:
        return f"{opcode & 0xFC:02X}{addr16 & 0xFFFF:04X}"

    @classmethod
    def encode_correction(cls, ref: ForwardRef, target_addr: int) -> Tuple[Optional[str], int, Optional[str]]:
        if ref.kind == RefKind.FMT3:
            disp = target_addr - (ref.instr_addr + 3)
            if disp < -2048 or disp > 2047:
                return (
                    None,
                    0x000,
                    f"out-of-range format 3 displacement ({disp}) for line {ref.rearranged_line_no}",
                )
            return cls.pack_format3(ref.opcode, ref.n, ref.i, ref.x, False, True, disp), 0x000, None

        if ref.kind == RefKind.FMT4:
            if target_addr < 0 or target_addr > 0xFFFFF:
                return None, 0x000, f"format 4 address out of range ({target_addr:X})"
            return cls.pack_format4(ref.opcode, ref.n, ref.i, ref.x, target_addr), 0x01F, None

        if ref.kind == RefKind.FMT6:
            if target_addr < 0 or target_addr > 0xFFFF:
                return (
                    None,
                    0x000,
                    f"format 6 address above FFFF ({target_addr:X}) for line {ref.rearranged_line_no}",
                )
            return cls.pack_format6(ref.opcode, target_addr), 0x00F, None

        if ref.kind == RefKind.WORD_ADDR:
            return f"{target_addr & 0xFFFFFF:06X}", 0x03F, None

        return None, 0x000, "invalid forward reference"

    def encode_statement(self, line: ParsedLine, instr_addr: int) -> EncodedStatement:
        expected_size = ParserRearranger.estimate_statement_byte_size(line)

        if line.parse_error:
            return EncodedStatement(
                byte_size=expected_size,
                flushes_open_t=(expected_size > 0),
                error=line.parse_error,
            )

        entry = ParserRearranger.lookup_optab(line.mnemonic)
        if entry is None:
            p = line.bad_prefix_str if line.has_invalid_prefix else line.prefix
            return EncodedStatement(
                byte_size=expected_size,
                flushes_open_t=(expected_size > 0),
                error=f"unknown instruction '{p}{line.mnemonic}'",
            )

        if entry.category == InstrCategory.UNSUPPORTED:
            return EncodedStatement(
                byte_size=0,
                error=f"unknown instruction '{line.mnemonic}'",
            )

        if line.has_invalid_prefix:
            return EncodedStatement(
                byte_size=expected_size,
                flushes_open_t=(expected_size > 0),
                error=f"wrong prefix '{line.bad_prefix_str}' on '{line.mnemonic}'",
            )

        if line.prefix in ("+", "&") and entry.category != InstrCategory.FORMAT_3_4_6:
            return EncodedStatement(
                byte_size=expected_size,
                flushes_open_t=(expected_size > 0),
                error=f"prefix '{line.prefix}' not allowed on '{line.mnemonic}'",
            )

        if entry.category == InstrCategory.FORMAT_1:
            return self._encode_format1(entry, line)
        if entry.category == InstrCategory.FORMAT_2:
            return self._encode_format2(entry, line)
        if entry.category == InstrCategory.FORMAT_5:
            return self._encode_format5(entry, line)
        if entry.category == InstrCategory.FORMAT_3_4_6:
            if line.prefix == "&":
                return self._encode_format6(entry, line, instr_addr)
            return self._encode_format3_or_4(entry, line, instr_addr, is_fmt4=(line.prefix == "+"))
        if entry.category == InstrCategory.DIRECTIVE:
            return self._encode_data_directive(line, instr_addr, expected_size)

        return EncodedStatement(byte_size=expected_size, flushes_open_t=True, error="unknown instruction")

    def _encode_format1(self, entry: OptabEntry, line: ParsedLine) -> EncodedStatement:
        if line.operand:
            return EncodedStatement(byte_size=1, flushes_open_t=True, error=f"bad operand '{line.operand}'")
        return EncodedStatement(byte_size=1, hex_code=f"{entry.opcode:02X}", reloc_mask=0x000)

    def _encode_format2(self, entry: OptabEntry, line: ParsedLine) -> EncodedStatement:
        op = line.operand.strip()
        if not op:
            return EncodedStatement(byte_size=2, flushes_open_t=True, error="bad operand")

        pat = entry.fmt2_pattern
        if pat == Fmt2Pattern.REG_ONLY:
            if "," in op or op.upper() not in REGISTERS:
                return EncodedStatement(byte_size=2, flushes_open_t=True, error=f"bad operand '{op}'")
            return EncodedStatement(byte_size=2, hex_code=f"{entry.opcode:02X}{REGISTERS[op.upper()]:X}0")

        if pat == Fmt2Pattern.IMM_ONLY:
            n_val = ParserRearranger.parse_decimal_int(op)
            if "," in op or n_val is None or not (0 <= n_val <= 15):
                return EncodedStatement(byte_size=2, flushes_open_t=True, error=f"bad operand '{op}'")
            return EncodedStatement(byte_size=2, hex_code=f"{entry.opcode:02X}{n_val:X}0")

        parts = op.split(",")
        if len(parts) != 2:
            return EncodedStatement(byte_size=2, flushes_open_t=True, error=f"bad operand '{op}'")
        r1 = REGISTERS.get(parts[0].strip().upper())
        if r1 is None:
            return EncodedStatement(byte_size=2, flushes_open_t=True, error=f"bad operand '{op}'")

        if pat == Fmt2Pattern.REG_REG:
            r2 = REGISTERS.get(parts[1].strip().upper())
            if r2 is None:
                return EncodedStatement(byte_size=2, flushes_open_t=True, error=f"bad operand '{op}'")
            return EncodedStatement(byte_size=2, hex_code=f"{entry.opcode:02X}{r1:X}{r2:X}")

        if pat == Fmt2Pattern.REG_IMM:
            n_val = ParserRearranger.parse_decimal_int(parts[1].strip())
            if n_val is None or not (1 <= n_val <= 16):
                return EncodedStatement(byte_size=2, flushes_open_t=True, error=f"bad operand '{op}'")
            return EncodedStatement(byte_size=2, hex_code=f"{entry.opcode:02X}{r1:X}{n_val - 1:X}")

        return EncodedStatement(byte_size=2, flushes_open_t=True, error="bad operand")

    def _encode_format5(self, entry: OptabEntry, line: ParsedLine) -> EncodedStatement:
        op = line.operand.strip()
        parts = op.split(",") if op else []
        if len(parts) != 2:
            return EncodedStatement(byte_size=3, flushes_open_t=True, error=f"bad operand '{op}'")

        reg_num = FMT5_ALLOWED_REGISTERS.get(parts[0].strip().upper())
        if reg_num is None:
            return EncodedStatement(
                byte_size=3,
                flushes_open_t=True,
                error=f"format 5 register error '{parts[0].strip()}'",
            )

        const_val = ParserRearranger.parse_decimal_int(parts[1].strip())
        if const_val is None or not (0 <= const_val <= 255):
            return EncodedStatement(
                byte_size=3,
                flushes_open_t=True,
                error=f"format 5 constant error '{parts[1].strip()}'",
            )

        return EncodedStatement(
            byte_size=3,
            hex_code=self.pack_format5(entry.opcode, reg_num, const_val),
            reloc_mask=0x000,
        )

    def _encode_format6(self, entry: OptabEntry, line: ParsedLine, instr_addr: int) -> EncodedStatement:
        op = line.operand.strip()
        if not entry.takes_operand:
            if op:
                return EncodedStatement(byte_size=3, flushes_open_t=True, error=f"bad operand '{op}'")
            return EncodedStatement(byte_size=3, hex_code=self.pack_format6(entry.opcode, 0), reloc_mask=0x000)

        if not op:
            return EncodedStatement(byte_size=3, flushes_open_t=True, error="bad operand")

        if op.startswith("#"):
            return EncodedStatement(byte_size=3, flushes_open_t=True, error="format 6 '#' not allowed")
        if op.startswith("@"):
            return EncodedStatement(byte_size=3, flushes_open_t=True, error="format 6 '@' not allowed")
        if not op.startswith("=") and "," in op:
            if op.split(",", 1)[1].strip().upper() == "X":
                return EncodedStatement(byte_size=3, flushes_open_t=True, error="format 6 ',X' not allowed")
            return EncodedStatement(byte_size=3, flushes_open_t=True, error=f"bad operand '{op}'")

        if op.startswith("="):
            close_q = op.find("'", 3) if len(op) >= 4 else -1
            if close_q != -1 and "," in op[close_q + 1:]:
                return EncodedStatement(byte_size=3, flushes_open_t=True, error="format 6 ',X' not allowed")
            canon, hex_bytes, err = ParserRearranger.parse_literal_token(op)
            if err is not None or canon is None or hex_bytes is None:
                return EncodedStatement(byte_size=3, flushes_open_t=True, error=err or "bad operand")

            lit = self.get_or_create_literal(canon, hex_bytes)
            if lit.placed:
                if lit.address > 0xFFFF:
                    return EncodedStatement(byte_size=3, flushes_open_t=True, error="format 6 address above FFFF")
                return EncodedStatement(
                    byte_size=3,
                    hex_code=self.pack_format6(entry.opcode, lit.address),
                    reloc_mask=0x00F,
                )

            lit.pending_refs.append(
                ForwardRef(instr_addr, line.rearranged_line_no, RefKind.FMT6, entry.opcode)
            )
            return EncodedStatement(byte_size=3, hex_code=self.pack_format6(entry.opcode, 0), reloc_mask=0x000)

        num_val = ParserRearranger.parse_decimal_int(op)
        if num_val is not None:
            if num_val < 0:
                return EncodedStatement(byte_size=3, flushes_open_t=True, error=f"bad operand '{op}'")
            if num_val > 0xFFFF:
                return EncodedStatement(byte_size=3, flushes_open_t=True, error="format 6 address above FFFF")
            return EncodedStatement(byte_size=3, hex_code=self.pack_format6(entry.opcode, num_val), reloc_mask=0x000)

        sym_name = op.upper()
        if not ParserRearranger.is_valid_symbol_name(sym_name):
            return EncodedStatement(byte_size=3, flushes_open_t=True, error=f"bad operand '{op}'")

        sym = self.lookup_symbol(sym_name)
        if sym is not None and sym.defined:
            if sym.address > 0xFFFF:
                return EncodedStatement(byte_size=3, flushes_open_t=True, error="format 6 address above FFFF")
            return EncodedStatement(
                byte_size=3,
                hex_code=self.pack_format6(entry.opcode, sym.address),
                reloc_mask=0x00F,
            )

        undef_sym = self.get_or_create_undefined_symbol(sym_name)
        undef_sym.pending_refs.append(
            ForwardRef(instr_addr, line.rearranged_line_no, RefKind.FMT6, entry.opcode)
        )
        return EncodedStatement(byte_size=3, hex_code=self.pack_format6(entry.opcode, 0), reloc_mask=0x000)

    def _encode_format3_or_4(
        self,
        entry: OptabEntry,
        line: ParsedLine,
        instr_addr: int,
        is_fmt4: bool,
    ) -> EncodedStatement:
        size = 4 if is_fmt4 else 3
        op = line.operand.strip()

        if not entry.takes_operand:
            if op:
                return EncodedStatement(byte_size=size, flushes_open_t=True, error=f"bad operand '{op}'")
            code = (
                self.pack_format4(entry.opcode, True, True, False, 0)
                if is_fmt4
                else self.pack_format3(entry.opcode, True, True, False, False, False, 0)
            )
            return EncodedStatement(byte_size=size, hex_code=code, reloc_mask=0x000)

        if not op:
            return EncodedStatement(byte_size=size, flushes_open_t=True, error="bad operand")

        n_flag, i_flag, x_flag = True, True, False
        inner = op

        if op.startswith("#"):
            n_flag, i_flag = False, True
            inner = op[1:].strip()
            if not inner or "," in inner or inner.startswith("="):
                return EncodedStatement(byte_size=size, flushes_open_t=True, error=f"bad operand '{op}'")
        elif op.startswith("@"):
            n_flag, i_flag = True, False
            inner = op[1:].strip()
            if not inner or "," in inner or inner.startswith("="):
                return EncodedStatement(byte_size=size, flushes_open_t=True, error=f"bad operand '{op}'")
        elif op.startswith("="):
            close_q = op.find("'", 3) if len(op) >= 4 else -1
            if close_q != -1 and "," in op[close_q + 1:]:
                after_c = op[close_q + 1:].strip()
                if after_c.startswith(",") and after_c[1:].strip().upper() == "X":
                    x_flag = True
                else:
                    return EncodedStatement(byte_size=size, flushes_open_t=True, error=f"bad operand '{op}'")
        elif "," in op:
            parts = op.split(",")
            if len(parts) != 2 or parts[1].strip().upper() != "X" or not parts[0].strip():
                return EncodedStatement(byte_size=size, flushes_open_t=True, error=f"bad operand '{op}'")
            x_flag = True
            inner = parts[0].strip()

        # Literal operand
        if inner.startswith("="):
            canon, hex_bytes, err = ParserRearranger.parse_literal_token(inner)
            if err is not None or canon is None or hex_bytes is None:
                return EncodedStatement(byte_size=size, flushes_open_t=True, error=err or "bad operand")

            lit = self.get_or_create_literal(canon, hex_bytes)
            if lit.placed:
                if is_fmt4:
                    if lit.address > 0xFFFFF:
                        return EncodedStatement(byte_size=4, flushes_open_t=True, error="address out of range")
                    return EncodedStatement(
                        byte_size=4,
                        hex_code=self.pack_format4(entry.opcode, n_flag, i_flag, x_flag, lit.address),
                        reloc_mask=0x01F,
                    )
                disp = lit.address - (instr_addr + 3)
                if disp < -2048 or disp > 2047:
                    return EncodedStatement(
                        byte_size=3,
                        flushes_open_t=True,
                        error=f"out-of-range format 3 displacement ({disp})",
                    )
                return EncodedStatement(
                    byte_size=3,
                    hex_code=self.pack_format3(entry.opcode, n_flag, i_flag, x_flag, False, True, disp),
                    reloc_mask=0x000,
                )

            lit.pending_refs.append(
                ForwardRef(
                    instr_addr,
                    line.rearranged_line_no,
                    RefKind.FMT4 if is_fmt4 else RefKind.FMT3,
                    entry.opcode,
                    n_flag,
                    i_flag,
                    x_flag,
                )
            )
            dummy_code = (
                self.pack_format4(entry.opcode, n_flag, i_flag, x_flag, 0)
                if is_fmt4
                else self.pack_format3(entry.opcode, n_flag, i_flag, x_flag, False, True, 0)
            )
            return EncodedStatement(byte_size=size, hex_code=dummy_code, reloc_mask=0x000)

        # Numeric constant operand
        const_val = ParserRearranger.parse_decimal_int(inner)
        if const_val is not None:
            if is_fmt4:
                if not (0 <= const_val <= 0xFFFFF):
                    return EncodedStatement(byte_size=4, flushes_open_t=True, error=f"bad operand '{op}'")
                return EncodedStatement(
                    byte_size=4,
                    hex_code=self.pack_format4(entry.opcode, n_flag, i_flag, x_flag, const_val),
                    reloc_mask=0x000,
                )
            if not (0 <= const_val <= 4095):
                return EncodedStatement(byte_size=3, flushes_open_t=True, error=f"bad operand '{op}'")
            return EncodedStatement(
                byte_size=3,
                hex_code=self.pack_format3(entry.opcode, n_flag, i_flag, x_flag, False, False, const_val),
                reloc_mask=0x000,
            )

        # Symbol operand
        sym_name = inner.upper()
        if not ParserRearranger.is_valid_symbol_name(sym_name):
            return EncodedStatement(byte_size=size, flushes_open_t=True, error=f"bad operand '{op}'")

        sym = self.lookup_symbol(sym_name)
        if sym is not None and sym.defined:
            if is_fmt4:
                if sym.address > 0xFFFFF:
                    return EncodedStatement(byte_size=4, flushes_open_t=True, error="address out of range")
                return EncodedStatement(
                    byte_size=4,
                    hex_code=self.pack_format4(entry.opcode, n_flag, i_flag, x_flag, sym.address),
                    reloc_mask=0x01F,
                )
            disp = sym.address - (instr_addr + 3)
            if disp < -2048 or disp > 2047:
                return EncodedStatement(
                    byte_size=3,
                    flushes_open_t=True,
                    error=f"out-of-range format 3 displacement ({disp})",
                )
            return EncodedStatement(
                byte_size=3,
                hex_code=self.pack_format3(entry.opcode, n_flag, i_flag, x_flag, False, True, disp),
                reloc_mask=0x000,
            )

        undef_sym = self.get_or_create_undefined_symbol(sym_name)
        undef_sym.pending_refs.append(
            ForwardRef(
                instr_addr,
                line.rearranged_line_no,
                RefKind.FMT4 if is_fmt4 else RefKind.FMT3,
                entry.opcode,
                n_flag,
                i_flag,
                x_flag,
            )
        )
        dummy_code = (
            self.pack_format4(entry.opcode, n_flag, i_flag, x_flag, 0)
            if is_fmt4
            else self.pack_format3(entry.opcode, n_flag, i_flag, x_flag, False, True, 0)
        )
        return EncodedStatement(byte_size=size, hex_code=dummy_code, reloc_mask=0x000)

    def _encode_data_directive(
        self,
        line: ParsedLine,
        instr_addr: int,
        expected_size: int,
    ) -> EncodedStatement:
        m = line.mnemonic
        op = line.operand.strip()

        if m in ("RESW", "RESB"):
            cnt = ParserRearranger.parse_decimal_int(op)
            if cnt is None or cnt < 0:
                return EncodedStatement(byte_size=expected_size, flushes_open_t=True, error=f"bad operand '{op}'")
            size = cnt * 3 if m == "RESW" else cnt
            return EncodedStatement(byte_size=size, flushes_open_t=True)

        if m == "WORD":
            if not op:
                return EncodedStatement(byte_size=3, flushes_open_t=True, error="bad operand")
            val = ParserRearranger.parse_decimal_int(op)
            if val is not None:
                if not (-8388608 <= val <= 16777215):
                    return EncodedStatement(byte_size=3, flushes_open_t=True, error=f"bad operand '{op}'")
                return EncodedStatement(byte_size=3, hex_code=f"{val & 0xFFFFFF:06X}", reloc_mask=0x000)

            sym_name = op.upper()
            if not ParserRearranger.is_valid_symbol_name(sym_name):
                return EncodedStatement(byte_size=3, flushes_open_t=True, error=f"bad operand '{op}'")

            sym = self.lookup_symbol(sym_name)
            if sym is not None and sym.defined:
                return EncodedStatement(
                    byte_size=3,
                    hex_code=f"{sym.address & 0xFFFFFF:06X}",
                    reloc_mask=0x03F,
                )

            undef_sym = self.get_or_create_undefined_symbol(sym_name)
            undef_sym.pending_refs.append(ForwardRef(instr_addr, line.rearranged_line_no, RefKind.WORD_ADDR))
            return EncodedStatement(byte_size=3, hex_code="000000", reloc_mask=0x000)

        if m == "BYTE":
            if len(op) < 3 or op[1] != "'" or not op.endswith("'"):
                return EncodedStatement(byte_size=expected_size, flushes_open_t=True, error=f"bad operand '{op}'")
            mode = op[0].upper()
            inner = op[2:-1]
            if not inner:
                return EncodedStatement(byte_size=expected_size, flushes_open_t=True, error=f"bad operand '{op}'")
            if mode == "C":
                hex_code = "".join(f"{ord(ch):02X}" for ch in inner)
                return EncodedStatement(byte_size=len(inner), hex_code=hex_code, reloc_mask=0x000)
            if mode == "X":
                if not all(ch in "0123456789abcdefABCDEF" for ch in inner):
                    return EncodedStatement(byte_size=expected_size, flushes_open_t=True, error=f"bad operand '{op}'")
                if len(inner) % 2 != 0:
                    return EncodedStatement(
                        byte_size=expected_size,
                        flushes_open_t=True,
                        error=f"odd number of hex digits in X'{inner}'",
                    )
                return EncodedStatement(byte_size=len(inner) // 2, hex_code=inner.upper(), reloc_mask=0x000)
            return EncodedStatement(byte_size=expected_size, flushes_open_t=True, error=f"bad operand '{op}'")

        return EncodedStatement(byte_size=0)
