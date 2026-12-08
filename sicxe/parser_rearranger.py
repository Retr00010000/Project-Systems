from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

from .models import (
    Fmt2Pattern,
    InstrCategory,
    OptabEntry,
    ParsedLine,
    RearrangementResult,
    VariableMoveDecision,
)


def _build_optab() -> Dict[str, OptabEntry]:
    table: Dict[str, OptabEntry] = {}

    def add1(m: str, op: int) -> None:
        table[m] = OptabEntry(m, op, InstrCategory.FORMAT_1, Fmt2Pattern.NONE, False)

    def add2(m: str, op: int, pat: Fmt2Pattern) -> None:
        table[m] = OptabEntry(m, op, InstrCategory.FORMAT_2, pat, True)

    def add34(m: str, op: int, takes_op: bool = True) -> None:
        table[m] = OptabEntry(m, op, InstrCategory.FORMAT_3_4_6, Fmt2Pattern.NONE, takes_op)

    def add5(m: str, op: int) -> None:
        table[m] = OptabEntry(m, op, InstrCategory.FORMAT_5, Fmt2Pattern.NONE, True)

    def add_dir(m: str, takes_op: bool = True) -> None:
        table[m] = OptabEntry(m, 0, InstrCategory.DIRECTIVE, Fmt2Pattern.NONE, takes_op)

    def add_unsup(m: str) -> None:
        table[m] = OptabEntry(m, 0, InstrCategory.UNSUPPORTED, Fmt2Pattern.NONE, True)

    # Format 1 (without SIO, HIO, TIO)
    add1("FIX", 0xC4)
    add1("FLOAT", 0xC0)
    add1("NORM", 0xC8)

    # Format 2
    add2("ADDR", 0x90, Fmt2Pattern.REG_REG)
    add2("CLEAR", 0xB4, Fmt2Pattern.REG_ONLY)
    add2("COMPR", 0xA0, Fmt2Pattern.REG_REG)
    add2("DIVR", 0x9C, Fmt2Pattern.REG_REG)
    add2("MULR", 0x98, Fmt2Pattern.REG_REG)
    add2("RMO", 0xAC, Fmt2Pattern.REG_REG)
    add2("SHIFTL", 0xA4, Fmt2Pattern.REG_IMM)
    add2("SHIFTR", 0xA8, Fmt2Pattern.REG_IMM)
    add2("SUBR", 0x94, Fmt2Pattern.REG_REG)
    add2("SVC", 0xB0, Fmt2Pattern.IMM_ONLY)
    add2("TIXR", 0xB8, Fmt2Pattern.REG_ONLY)

    # Format 3, 4, and 6
    add34("ADD", 0x18)
    add34("ADDF", 0x58)
    add34("AND", 0x40)
    add34("COMP", 0x28)
    add34("COMPF", 0x88)
    add34("DIV", 0x24)
    add34("DIVF", 0x64)
    add34("J", 0x3C)
    add34("JEQ", 0x30)
    add34("JGT", 0x34)
    add34("JLT", 0x38)
    add34("JSUB", 0x48)
    add34("LDA", 0x00)
    add34("LDB", 0x68)
    add34("LDCH", 0x50)
    add34("LDF", 0x70)
    add34("LDL", 0x08)
    add34("LDS", 0x6C)
    add34("LDT", 0x74)
    add34("LDX", 0x04)
    add34("LPS", 0xD0)
    add34("MUL", 0x20)
    add34("MULF", 0x60)
    add34("OR", 0x44)
    add34("RD", 0xD8)
    add34("RSUB", 0x4C, takes_op=False)
    add34("SSK", 0xEC)
    add34("STA", 0x0C)
    add34("STB", 0x78)
    add34("STCH", 0x54)
    add34("STF", 0x80)
    add34("STI", 0xD4)
    add34("STL", 0x14)
    add34("STS", 0x7C)
    add34("STSW", 0xE8)
    add34("STT", 0x84)
    add34("STX", 0x10)
    add34("SUB", 0x1C)
    add34("SUBF", 0x5C)
    add34("TD", 0xE0)
    add34("TIX", 0x2C)
    add34("WD", 0xDC)

    # Format 5
    add5("ADDK", 0xF8)
    add5("SUBK", 0xF9)

    # Supported directives
    add_dir("START", takes_op=True)
    add_dir("END", takes_op=False)
    add_dir("LTORG", takes_op=False)
    add_dir("RESW", takes_op=True)
    add_dir("RESB", takes_op=True)
    add_dir("WORD", takes_op=True)
    add_dir("BYTE", takes_op=True)

    # Unsupported directives
    for d in ("BASE", "NOBASE", "EQU", "ORG", "USE", "CSECT", "EXTDEF", "EXTREF"):
        add_unsup(d)

    return table


OPTAB: Dict[str, OptabEntry] = _build_optab()

REGISTERS: Dict[str, int] = {
    "A": 0,
    "X": 1,
    "L": 2,
    "B": 3,
    "S": 4,
    "T": 5,
    "F": 6,
    "PC": 8,
    "SW": 9,
}

FMT5_ALLOWED_REGISTERS: Dict[str, int] = {
    "A": 0,
    "X": 1,
    "L": 2,
    "B": 3,
    "S": 4,
    "T": 5,
}


@dataclass
class _WsAdvance:
    next_pos: int
    visual_col: int
    spaces_count: int
    tabs_count: int


@dataclass
class _Fmt3Eval:
    orig_line_no: int
    statement: str
    is_literal: bool
    target_key: str
    target_resolved: bool = False
    disp: int = 0
    in_range: bool = False


@dataclass
class _LayoutSimResult:
    line_addr: Dict[int, int]
    sym_addr: Dict[str, int]
    lit_addr: Dict[str, int]
    fmt3_evals: Dict[int, _Fmt3Eval]


class ParserRearranger:
    @staticmethod
    def lookup_optab(mnemonic: str) -> Optional[OptabEntry]:
        return OPTAB.get(mnemonic.upper())

    @staticmethod
    def is_valid_symbol_name(name: str) -> bool:
        if not name or not name[0].isalpha():
            return False
        return all(ch.isalnum() or ch == "_" for ch in name)

    @staticmethod
    def parse_decimal_int(text: str) -> Optional[int]:
        if not text:
            return None
        if text[0] in ("+", "-"):
            if len(text) == 1 or not text[1:].isdigit():
                return None
        elif not text.isdigit():
            return None
        try:
            return int(text, 10)
        except ValueError:
            return None

    @staticmethod
    def parse_hex_uint(text: str) -> Optional[int]:
        if not text or len(text) > 8:
            return None
        if not all(ch in "0123456789abcdefABCDEF" for ch in text):
            return None
        return int(text, 16)

    @staticmethod
    def _skip_ws(line: str, pos: int, col: int) -> _WsAdvance:
        spaces = 0
        tabs = 0
        while pos < len(line):
            c = line[pos]
            if c == " ":
                spaces += 1
                col += 1
                pos += 1
            elif c == "\t":
                tabs += 1
                col = ((col // 8) + 1) * 8
                pos += 1
            else:
                break
        return _WsAdvance(pos, col, spaces, tabs)

    @staticmethod
    def _read_token(line: str, pos: int, col: int) -> Tuple[str, int, int]:
        start = pos
        while pos < len(line) and not line[pos].isspace():
            pos += 1
            col += 1
        return line[start:pos], pos, col

    @staticmethod
    def _split_prefix_mnemonic(op_token: str, pl: ParsedLine) -> None:
        idx = 0
        while idx < len(op_token) and not op_token[idx].isalnum():
            idx += 1
        if idx == 0:
            pl.prefix = ""
            pl.mnemonic = op_token.upper()
        elif idx == 1 and op_token[0] in ("+", "&"):
            pl.prefix = op_token[0]
            pl.mnemonic = op_token[1:].upper()
            if not pl.mnemonic:
                pl.has_invalid_prefix = True
                pl.bad_prefix_str = op_token
        else:
            pl.has_invalid_prefix = True
            pl.bad_prefix_str = op_token[:idx]
            pl.prefix = op_token[0]
            pl.mnemonic = op_token[idx:].upper()

    @staticmethod
    def _starts_with_quoted_spec(line: str, pos: int) -> Optional[int]:
        if pos + 2 <= len(line) and line[pos].upper() in ("C", "X") and line[pos + 1] == "'":
            return pos + 1
        if (
            pos + 3 <= len(line)
            and line[pos] == "="
            and line[pos + 1].upper() in ("C", "X")
            and line[pos + 2] == "'"
        ):
            return pos + 2
        return None

    @classmethod
    def parse_line(cls, raw_input: str, line_no: int) -> ParsedLine:
        raw = raw_input.rstrip("\r\n")
        pl = ParsedLine(original_line_no=line_no, rearranged_line_no=line_no, raw_line=raw)

        lead = cls._skip_ws(raw, 0, 0)
        if lead.next_pos >= len(raw) or raw[lead.next_pos] == ".":
            pl.is_comment_or_blank = True
            if lead.next_pos < len(raw):
                pl.comment = raw[lead.next_pos:].strip()
            return pl

        pos, col = lead.next_pos, lead.visual_col
        has_leading_ws = lead.next_pos > 0
        first_tok, pos, col = cls._read_token(raw, pos, col)
        first_upper = first_tok.upper()

        first_is_label = False
        if not has_leading_ws:
            if first_tok[0] in ("+", "&"):
                first_is_label = False
            elif first_upper in ("LTORG", "END"):
                ws2 = cls._skip_ws(raw, pos, col)
                if ws2.next_pos < len(raw) and raw[ws2.next_pos] != ".":
                    sec_tok, _, _ = cls._read_token(raw, ws2.next_pos, ws2.visual_col)
                    sec_clean = sec_tok[1:].upper() if sec_tok[:1] in ("+", "&") else sec_tok.upper()
                    first_is_label = cls.lookup_optab(sec_clean) is not None and first_upper not in ("END", "LTORG")
                else:
                    first_is_label = False
            else:
                ws2 = cls._skip_ws(raw, pos, col)
                e1 = cls.lookup_optab(first_upper)
                if (ws2.next_pos >= len(raw) or raw[ws2.next_pos] == ".") and e1 is not None and not e1.takes_operand:
                    first_is_label = False
                else:
                    first_is_label = True
        else:
            # Handle labels that have accidental leading spaces when token 1 is not in OPTAB
            # and token 2 is a known instruction or directive.
            if first_tok[0] not in ("+", "&") and cls.lookup_optab(first_upper) is None and cls.is_valid_symbol_name(first_upper):
                ws2 = cls._skip_ws(raw, pos, col)
                if ws2.next_pos < len(raw) and raw[ws2.next_pos] != ".":
                    sec_tok, _, _ = cls._read_token(raw, ws2.next_pos, ws2.visual_col)
                    sec_clean = sec_tok[1:].upper() if sec_tok[:1] in ("+", "&") else sec_tok.upper()
                    if cls.lookup_optab(sec_clean) is not None:
                        first_is_label = True

        if first_is_label:
            pl.label = first_upper
            if not cls.is_valid_symbol_name(pl.label):
                pl.parse_error = f"bad label '{first_tok}'"
            ws_after_lbl = cls._skip_ws(raw, pos, col)
            pos, col = ws_after_lbl.next_pos, ws_after_lbl.visual_col
            if pos >= len(raw) or raw[pos] == ".":
                pl.parse_error = f"missing instruction after label '{pl.label}'"
                if pos < len(raw):
                    pl.comment = raw[pos:].strip()
                return pl
            op_token, pos, col = cls._read_token(raw, pos, col)
        else:
            op_token = first_tok

        cls._split_prefix_mnemonic(op_token, pl)
        op_entry = cls.lookup_optab(pl.mnemonic)

        ws_op = cls._skip_ws(raw, pos, col)
        pos, col = ws_op.next_pos, ws_op.visual_col
        if pos >= len(raw) or raw[pos] == ".":
            if pos < len(raw):
                pl.comment = raw[pos:].strip()
            return pl

        takes_no_op = op_entry is not None and not op_entry.takes_operand and pl.mnemonic != "END"
        is_end_dir = pl.mnemonic == "END"
        if takes_no_op or is_end_dir:
            if ws_op.tabs_count >= 2 or ws_op.spaces_count >= 10 or col >= 30:
                pl.comment = raw[pos:].strip()
                return pl

        quote_open = cls._starts_with_quoted_spec(raw, pos)
        if quote_open is not None:
            close_quote = raw.find("'", quote_open + 1)
            if close_quote == -1:
                pl.operand = raw[pos:].strip()
                return pl
            after_q = close_quote + 1
            while after_q < len(raw) and not raw[after_q].isspace():
                after_q += 1
            pl.operand = raw[pos:after_q]
            col += after_q - pos
            pos = after_q

            if pl.operand.endswith(","):
                ws_comma = cls._skip_ws(raw, pos, col)
                if ws_comma.next_pos < len(raw) and raw[ws_comma.next_pos] != ".":
                    part2, pos, col = cls._read_token(raw, ws_comma.next_pos, ws_comma.visual_col)
                    pl.operand += part2
        else:
            part1, pos, col = cls._read_token(raw, pos, col)
            pl.operand = part1

            if pl.operand.endswith(","):
                ws_comma = cls._skip_ws(raw, pos, col)
                if ws_comma.next_pos < len(raw) and raw[ws_comma.next_pos] != ".":
                    part2, pos, col = cls._read_token(raw, ws_comma.next_pos, ws_comma.visual_col)
                    pl.operand += part2
            else:
                ws_next = cls._skip_ws(raw, pos, col)
                if ws_next.next_pos < len(raw) and raw[ws_next.next_pos] == ",":
                    pos = ws_next.next_pos + 1
                    col = ws_next.visual_col + 1
                    pl.operand += ","
                    ws_after_c = cls._skip_ws(raw, pos, col)
                    if ws_after_c.next_pos < len(raw) and raw[ws_after_c.next_pos] != ".":
                        part2, pos, col = cls._read_token(raw, ws_after_c.next_pos, ws_after_c.visual_col)
                        pl.operand += part2

            ws_expr = cls._skip_ws(raw, pos, col)
            if (
                ws_expr.next_pos < len(raw)
                and ws_expr.tabs_count < 2
                and ws_expr.spaces_count < 6
                and ws_expr.visual_col < 32
                and raw[ws_expr.next_pos] in ("+", "-", "*", "/")
            ):
                op_sym, pos, col = cls._read_token(raw, ws_expr.next_pos, ws_expr.visual_col)
                pl.operand += op_sym
                ws_rhs = cls._skip_ws(raw, pos, col)
                if ws_rhs.next_pos < len(raw) and raw[ws_rhs.next_pos] != "." and ws_rhs.spaces_count < 6:
                    rhs_tok, pos, col = cls._read_token(raw, ws_rhs.next_pos, ws_rhs.visual_col)
                    pl.operand += rhs_tok

        ws_trail = cls._skip_ws(raw, pos, col)
        if ws_trail.next_pos < len(raw):
            pl.comment = raw[ws_trail.next_pos:].strip()
        return pl

    @classmethod
    def parse_source(cls, content: str) -> List[ParsedLine]:
        return [cls.parse_line(raw, idx + 1) for idx, raw in enumerate(content.splitlines())]

    @classmethod
    def estimate_statement_byte_size(cls, line: ParsedLine) -> int:
        if line.is_comment_or_blank or not line.mnemonic:
            return 0
        entry = cls.lookup_optab(line.mnemonic)
        if entry is None:
            return 4 if line.prefix == "+" else 3

        if entry.category == InstrCategory.UNSUPPORTED:
            return 0
        if entry.category == InstrCategory.FORMAT_1:
            return 1
        if entry.category == InstrCategory.FORMAT_2:
            return 2
        if entry.category == InstrCategory.FORMAT_5:
            return 3
        if entry.category == InstrCategory.FORMAT_3_4_6:
            return 4 if (line.prefix == "+" and not line.has_invalid_prefix) else 3
        if entry.category == InstrCategory.DIRECTIVE:
            m = line.mnemonic
            if m in ("START", "END", "LTORG"):
                return 0
            if m == "WORD":
                return 3
            if m == "RESW":
                cnt = cls.parse_decimal_int(line.operand)
                return cnt * 3 if (cnt is not None and cnt >= 0) else 3
            if m == "RESB":
                cnt = cls.parse_decimal_int(line.operand)
                return cnt if (cnt is not None and cnt >= 0) else 1
            if m == "BYTE":
                op = line.operand
                if len(op) >= 3 and op[1] == "'":
                    mode = op[0].upper()
                    close_q = op.find("'", 2)
                    inner = op[2:close_q] if close_q != -1 else op[2:]
                    if mode == "C":
                        return max(1, len(inner))
                    if mode == "X":
                        return max(1, (len(inner) + 1) // 2)
                return 1
        return 3

    @classmethod
    def parse_literal_token(cls, raw_operand: str) -> Tuple[Optional[str], Optional[str], Optional[str]]:
        op = raw_operand
        if not op.startswith("=") or len(op) < 4 or op[2] != "'":
            return None, None, f"bad literal operand '{raw_operand}'"
        kind = op[1].upper()
        if kind not in ("C", "X"):
            return None, None, f"bad literal operand '{raw_operand}'"

        close_q = op.find("'", 3)
        if close_q == -1:
            return None, None, f"unclosed quote in literal '{raw_operand}'"

        trailing = op[close_q + 1:].strip()
        if trailing:
            if trailing.startswith(","):
                if trailing[1:].strip().upper() != "X":
                    return None, None, f"bad index register in '{raw_operand}'"
            else:
                return None, None, f"bad literal operand '{raw_operand}'"

        inner = op[3:close_q]
        if not inner:
            return None, None, f"empty literal '{raw_operand}'"

        if kind == "C":
            hex_bytes = "".join(f"{ord(ch):02X}" for ch in inner)
            return f"=C'{inner}'", hex_bytes, None

        if not all(ch in "0123456789abcdefABCDEF" for ch in inner):
            return None, None, f"invalid hex digit in literal '{raw_operand}'"
        if len(inner) % 2 != 0:
            return None, None, f"odd number of hex digits in X'{inner}'"
        norm_hex = inner.upper()
        return f"=X'{norm_hex}'", norm_hex, None

    @classmethod
    def _extract_fmt3_target(cls, line: ParsedLine) -> Optional[Tuple[bool, str]]:
        if line.is_comment_or_blank or line.has_invalid_prefix or line.prefix != "":
            return None
        entry = cls.lookup_optab(line.mnemonic)
        if entry is None or entry.category != InstrCategory.FORMAT_3_4_6 or not entry.takes_operand:
            return None
        if not line.operand:
            return None

        op = line.operand
        if op.startswith("="):
            canon, _, err = cls.parse_literal_token(op)
            if err is None and canon is not None:
                return True, canon
            return None

        if op[0] in ("#", "@"):
            if "," in op:
                return None
            op = op[1:]
        elif "," in op:
            base, suffix = op.split(",", 1)
            if suffix.strip().upper() != "X":
                return None
            op = base.strip()

        if cls.parse_decimal_int(op) is not None:
            return None
        sym = op.upper()
        if not cls.is_valid_symbol_name(sym):
            return None
        return False, sym

    @classmethod
    def _simulate_layout(cls, lines: List[ParsedLine], start_addr: int) -> _LayoutSimResult:
        line_addr: Dict[int, int] = {}
        sym_addr: Dict[str, int] = {}
        lit_addr: Dict[str, int] = {}
        fmt3_evals: Dict[int, _Fmt3Eval] = {}

        locctr = start_addr
        lits: List[Tuple[str, int]] = []
        lit_placed: Set[str] = set()
        lit_seen: Set[str] = set()

        def flush_pool() -> None:
            nonlocal locctr
            for text, length in lits:
                if text not in lit_placed:
                    lit_placed.add(text)
                    lit_addr[text] = locctr
                    locctr += length

        for line in lines:
            line_addr[line.original_line_no] = locctr
            if line.is_comment_or_blank:
                continue
            if line.mnemonic == "START":
                locctr = start_addr
                line_addr[line.original_line_no] = locctr
                continue

            if line.label and line.mnemonic != "END":
                if line.label not in sym_addr:
                    sym_addr[line.label] = locctr

            if line.mnemonic == "LTORG":
                flush_pool()
                continue
            if line.mnemonic == "END":
                flush_pool()
                break

            if line.operand.startswith("="):
                canon, hex_bytes, err = cls.parse_literal_token(line.operand)
                if err is None and canon is not None and hex_bytes is not None:
                    if canon not in lit_seen:
                        lit_seen.add(canon)
                        lits.append((canon, len(hex_bytes) // 2))

            locctr += cls.estimate_statement_byte_size(line)

        flush_pool()

        for line in lines:
            extracted = cls._extract_fmt3_target(line)
            if extracted is None:
                continue
            is_lit, key = extracted
            ev = _Fmt3Eval(
                orig_line_no=line.original_line_no,
                statement=line.raw_line.strip(),
                is_literal=is_lit,
                target_key=key,
            )
            pc = line_addr[line.original_line_no] + 3
            target_map = lit_addr if is_lit else sym_addr
            if key in target_map:
                ev.target_resolved = True
                ev.disp = target_map[key] - pc
                ev.in_range = -2048 <= ev.disp <= 2047
            fmt3_evals[line.original_line_no] = ev

        return _LayoutSimResult(line_addr, sym_addr, lit_addr, fmt3_evals)

    @classmethod
    def _is_valid_byte_constant(cls, op: str) -> bool:
        if len(op) < 4 or op[1] != "'" or not op.endswith("'"):
            return False
        mode = op[0].upper()
        inner = op[2:-1]
        if not inner:
            return False
        if mode == "C":
            return True
        if mode == "X":
            return len(inner) % 2 == 0 and all(ch in "0123456789abcdefABCDEF" for ch in inner)
        return False

    @classmethod
    def _classify_variable_line(cls, line: ParsedLine) -> str:
        if line.is_comment_or_blank or not line.label or line.parse_error:
            return "NONE"
        if line.has_invalid_prefix or line.prefix != "":
            return "NONE"
        if not cls.is_valid_symbol_name(line.label):
            return "NONE"

        if line.mnemonic in ("RESW", "RESB"):
            val = cls.parse_decimal_int(line.operand)
            return "MOVABLE" if (val is not None and val >= 0) else "NONE"
        if line.mnemonic == "BYTE":
            return "MOVABLE" if cls._is_valid_byte_constant(line.operand) else "NONE"
        if line.mnemonic == "WORD":
            if cls.parse_decimal_int(line.operand) is not None:
                return "MOVABLE"
            if cls.is_valid_symbol_name(line.operand.upper()):
                return "WORD_LABEL"
        return "NONE"

    @staticmethod
    def _build_ordering(
        original_lines: List[ParsedLine],
        start_idx: Optional[int],
        moved_orig_nos: Set[int],
    ) -> List[ParsedLine]:
        moved_block = [l for l in original_lines if l.original_line_no in moved_orig_nos]
        if start_idx is None:
            rest = [l for l in original_lines if l.original_line_no not in moved_orig_nos]
            return moved_block + rest

        out: List[ParsedLine] = []
        for idx, line in enumerate(original_lines):
            if line.original_line_no not in moved_orig_nos:
                out.append(line)
            if idx == start_idx:
                out.extend(moved_block)
        return out

    @classmethod
    def rearrange_source(cls, original_lines: List[ParsedLine]) -> RearrangementResult:
        # Move variable definitions after START without changing Format 3 assembly
        result = RearrangementResult()
        if not original_lines:
            return result

        start_idx: Optional[int] = None
        start_addr = 0
        label_counts: Dict[str, int] = {}

        for idx, line in enumerate(original_lines):
            if line.is_comment_or_blank:
                continue
            if start_idx is None and line.mnemonic == "START":
                start_idx = idx
                parsed_hex = cls.parse_hex_uint(line.operand)
                if parsed_hex is not None:
                    start_addr = parsed_hex
                continue
            if line.label and line.mnemonic != "END":
                label_counts[line.label] = label_counts.get(line.label, 0) + 1

        orig_sim = cls._simulate_layout(original_lines, start_addr)
        accepted_moves: Set[int] = set()

        candidates: List[Tuple[ParsedLine, str]] = []
        for line in original_lines:
            vclass = cls._classify_variable_line(line)
            if vclass != "NONE":
                candidates.append((line, vclass))

        for cand_line, vclass in candidates:
            dec = VariableMoveDecision(
                label=cand_line.label,
                original_line_no=cand_line.original_line_no,
                raw_statement=cand_line.raw_line.strip(),
                original_addr=orig_sim.line_addr[cand_line.original_line_no],
            )

            if vclass == "WORD_LABEL":
                dec.is_word_with_label = True
                dec.moved = False
                dec.reason = f"WORD with label operand '{cand_line.operand}' is not moved"
                result.report.append(dec)
                continue

            if label_counts.get(cand_line.label, 0) > 1:
                dec.moved = False
                dec.reason = f"Duplicate label '{cand_line.label}' not moved"
                result.report.append(dec)
                continue

            trial_moves = set(accepted_moves)
            trial_moves.add(cand_line.original_line_no)
            trial_lines = cls._build_ordering(original_lines, start_idx, trial_moves)
            trial_sim = cls._simulate_layout(trial_lines, start_addr)

            blocker_orig: Optional[_Fmt3Eval] = None
            blocker_trial: Optional[_Fmt3Eval] = None

            for line in original_lines:
                o_ev = orig_sim.fmt3_evals.get(line.original_line_no)
                if o_ev is None or o_ev.is_literal or o_ev.target_key != cand_line.label:
                    continue
                if not o_ev.target_resolved:
                    continue
                t_ev = trial_sim.fmt3_evals[line.original_line_no]
                if o_ev.in_range != t_ev.in_range:
                    blocker_orig = o_ev
                    blocker_trial = t_ev
                    break

            if blocker_orig is None:
                for line in original_lines:
                    o_ev = orig_sim.fmt3_evals.get(line.original_line_no)
                    if o_ev is None or not o_ev.target_resolved:
                        continue
                    t_ev = trial_sim.fmt3_evals[line.original_line_no]
                    if o_ev.in_range != t_ev.in_range:
                        blocker_orig = o_ev
                        blocker_trial = t_ev
                        break

            if blocker_orig is not None and blocker_trial is not None:
                dec.moved = False
                dec.preventing_orig_line_no = blocker_orig.orig_line_no
                dec.preventing_statement = blocker_orig.statement
                dec.reason = (
                    f"Prevented by line {blocker_orig.orig_line_no}: "
                    f"{blocker_orig.statement} "
                    f"(disp {blocker_orig.disp} -> {blocker_trial.disp})"
                )
            else:
                dec.moved = True
                accepted_moves.add(cand_line.original_line_no)
                dec.reason = "Moved after START"

            result.report.append(dec)

        raw_rearranged = cls._build_ordering(original_lines, start_idx, accepted_moves)
        final_lines: List[ParsedLine] = []
        for idx, l in enumerate(raw_rearranged):
            final_lines.append(
                ParsedLine(
                    original_line_no=l.original_line_no,
                    rearranged_line_no=idx + 1,
                    raw_line=l.raw_line,
                    is_comment_or_blank=l.is_comment_or_blank,
                    label=l.label,
                    prefix=l.prefix,
                    has_invalid_prefix=l.has_invalid_prefix,
                    bad_prefix_str=l.bad_prefix_str,
                    mnemonic=l.mnemonic,
                    operand=l.operand,
                    comment=l.comment,
                    parse_error=l.parse_error,
                )
            )

        result.rearranged_lines = final_lines
        final_sim = cls._simulate_layout(final_lines, start_addr)
        for dec in result.report:
            dec.final_addr = final_sim.line_addr[dec.original_line_no]

        return result

    @staticmethod
    def format_rearranged_source(lines: List[ParsedLine]) -> str:
        return "\n".join(l.raw_line for l in lines) + ("\n" if lines else "")
