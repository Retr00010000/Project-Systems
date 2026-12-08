from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional


class InstrCategory(Enum):
    FORMAT_1 = "FORMAT_1"
    FORMAT_2 = "FORMAT_2"
    FORMAT_3_4_6 = "FORMAT_3_4_6"
    FORMAT_5 = "FORMAT_5"
    DIRECTIVE = "DIRECTIVE"
    UNSUPPORTED = "UNSUPPORTED"
    UNKNOWN = "UNKNOWN"


class Fmt2Pattern(Enum):
    NONE = "NONE"
    REG_REG = "REG_REG"
    REG_ONLY = "REG_ONLY"
    REG_IMM = "REG_IMM"
    IMM_ONLY = "IMM_ONLY"


@dataclass(frozen=True)
class OptabEntry:
    mnemonic: str
    opcode: int
    category: InstrCategory
    fmt2_pattern: Fmt2Pattern = Fmt2Pattern.NONE
    takes_operand: bool = True


@dataclass
class ParsedLine:
    original_line_no: int
    rearranged_line_no: int
    raw_line: str
    is_comment_or_blank: bool = False
    label: str = ""
    prefix: str = ""
    has_invalid_prefix: bool = False
    bad_prefix_str: str = ""
    mnemonic: str = ""
    operand: str = ""
    comment: str = ""
    parse_error: str = ""


@dataclass
class VariableMoveDecision:
    label: str
    original_line_no: int
    raw_statement: str
    is_word_with_label: bool = False
    moved: bool = False
    original_addr: int = 0
    final_addr: int = 0
    preventing_orig_line_no: Optional[int] = None
    preventing_statement: str = ""
    reason: str = ""


@dataclass
class RearrangementResult:
    rearranged_lines: List[ParsedLine] = field(default_factory=list)
    report: List[VariableMoveDecision] = field(default_factory=list)


class RefKind(Enum):
    FMT3 = "FMT3"
    FMT4 = "FMT4"
    FMT6 = "FMT6"
    WORD_ADDR = "WORD_ADDR"


@dataclass
class ForwardRef:
    instr_addr: int
    rearranged_line_no: int
    kind: RefKind
    opcode: int = 0
    n: bool = False
    i: bool = False
    x: bool = False
    statement_text: str = ""


@dataclass
class SymEntry:
    name: str
    address: int = 0
    defined: bool = False
    pending_refs: List[ForwardRef] = field(default_factory=list)


@dataclass
class LitEntry:
    text: str
    hex_bytes: str
    length: int
    address: int = 0
    placed: bool = False
    pending_refs: List[ForwardRef] = field(default_factory=list)


@dataclass
class TRecord:
    start_addr: int
    byte_length: int = 0
    mask: int = 0x000
    object_items: List[str] = field(default_factory=list)
    is_open: bool = False
    is_correction: bool = False

    def format_record(self, mark_open: bool = False) -> str:
        code_str = " ".join(self.object_items)
        base = f"T {self.start_addr:06X} {self.byte_length:02X} {self.mask:03X}"
        if code_str:
            base += f" {code_str}"
        if mark_open and self.is_open:
            base += "   [OPEN]"
        return base


@dataclass
class TraceSnapshot:
    line_no: int
    orig_line_no: int
    line_addr: int
    next_locctr: int
    is_comment: bool
    statement: str
    object_code: str = ""
    reloc_mask: int = 0x000
    errors: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    h_record: str = ""
    t_records: List[TRecord] = field(default_factory=list)
    has_e_record: bool = False
    e_record: str = ""
    symtab: List[SymEntry] = field(default_factory=list)
    littab: List[LitEntry] = field(default_factory=list)


@dataclass
class AssemblyOutput:
    rearrangement: RearrangementResult
    program_name: str
    start_addr: int
    program_length: int
    entry_addr: int
    h_record_final: str
    final_t_records: List[TRecord]
    e_record_final: str
    trace: List[TraceSnapshot]
    all_errors: List[str]
