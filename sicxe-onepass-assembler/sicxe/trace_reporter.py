from pathlib import Path
from typing import Dict, List

from .models import AssemblyOutput, ForwardRef, TraceSnapshot
from .parser_rearranger import ParserRearranger


class TraceReporter:
    @staticmethod
    def format_object_program(output: AssemblyOutput) -> str:
        lines: List[str] = []
        if output.h_record_final:
            lines.append(output.h_record_final)
        for t_rec in output.final_t_records:
            lines.append(t_rec.format_record(mark_open=False))
        if output.e_record_final:
            lines.append(output.e_record_final)
        return "\n".join(lines) + ("\n" if lines else "")

    @staticmethod
    def _format_ref_list(refs: List[ForwardRef]) -> str:
        if not refs:
            return "(none)"
        return ", ".join(f"@{r.instr_addr:06X} (line {r.rearranged_line_no})" for r in refs)

    @classmethod
    def format_rearrangement_report(cls, output: AssemblyOutput) -> str:
        out: List[str] = []
        sep = "=" * 90
        out.append(sep)
        out.append("SOURCE REARRANGEMENT REPORT")
        out.append(sep)

        report = output.rearrangement.report
        if not report:
            out.append("No labeled variables found.")
            out.append("")
            return "\n".join(out)

        out.append(f"{'VARIABLE':<10} | {'ORIG LINE':<9} | {'ORIG->NEW':<15} | {'STATUS':<10} | DETAILS")
        out.append("-" * 90)

        for dec in report:
            status = "MOVED" if dec.moved else "NOT MOVED"
            addr_span = f"{dec.original_addr:06X}->{dec.final_addr:06X}"
            detail = f"Moved after START [{dec.raw_statement}]" if dec.moved else dec.reason
            out.append(f"{dec.label:<10} | {dec.original_line_no:<9} | {addr_span:<15} | {status:<10} | {detail}")

        out.append("")
        return "\n".join(out)

    @classmethod
    def _format_step_snapshot(cls, snap: TraceSnapshot) -> str:
        out: List[str] = []
        out.append("-" * 90)
        out.append(f"LINE {snap.line_no:>3} | LOCCTR: {snap.line_addr:06X} -> {snap.next_locctr:06X} | {snap.statement}")
        out.append("-" * 90)

        if snap.is_comment:
            out.append("  Object Code : (comment)")
        elif snap.errors and not snap.object_code:
            out.append("  Object Code : (none - error)")
        else:
            out.append(f"  Object Code : {snap.object_code if snap.object_code else '(none)'}")

        for note in snap.notes:
            out.append(f"  Note        : {note}")
        for err in snap.errors:
            out.append(f"  {err}")

        out.append("")
        out.append("  SYMTAB:")
        if not snap.symtab:
            out.append("    (empty)")
        else:
            out.append(f"    {'NAME':<10} {'ADDRESS':<8} {'DEFINED':<9} PENDING REFERENCES")
            for sym in snap.symtab:
                addr_str = f"{sym.address:06X}" if sym.defined else "------"
                def_str = "YES" if sym.defined else "NO"
                out.append(f"    {sym.name:<10} {addr_str:<8} {def_str:<9} {cls._format_ref_list(sym.pending_refs)}")

        out.append("")
        out.append("  LITTAB:")
        if not snap.littab:
            out.append("    (empty)")
        else:
            out.append(f"    {'LITERAL':<16} {'LEN':<5} {'ADDRESS':<8} {'PLACED':<8} PENDING REFERENCES")
            for lit in snap.littab:
                addr_str = f"{lit.address:06X}" if lit.placed else "------"
                placed_str = "YES" if lit.placed else "NO"
                out.append(
                    f"    {lit.text:<16} {lit.length:<5} {addr_str:<8} {placed_str:<8} "
                    f"{cls._format_ref_list(lit.pending_refs)}"
                )

        out.append("")
        out.append("  Object Records:")
        if not snap.h_record and not snap.t_records and not snap.has_e_record:
            out.append("    (none)")
        else:
            if snap.h_record:
                out.append(f"    {snap.h_record}")
            for t_rec in snap.t_records:
                out.append(f"    {t_rec.format_record(mark_open=True)}")
            if snap.has_e_record and snap.e_record:
                out.append(f"    {snap.e_record}")

        out.append("")
        return "\n".join(out)

    @classmethod
    def format_trace_file(cls, output: AssemblyOutput) -> str:
        sections: List[str] = [cls.format_rearrangement_report(output)]
        sep = "=" * 90
        sections.append(sep)
        sections.append("LINE-BY-LINE TRACE")
        sections.append(sep)
        for snap in output.trace:
            sections.append(cls._format_step_snapshot(snap))
        return "\n".join(sections)

    @classmethod
    def write_deliverables(
        cls,
        output: AssemblyOutput,
        output_dir: Path,
        stem_prefix: str = "TESTFW_student",
    ) -> Dict[str, Path]:
        output_dir.mkdir(parents=True, exist_ok=True)
        rearranged_path = output_dir / f"{stem_prefix}_rearranged.txt"
        obj_path = output_dir / f"{stem_prefix}_obj.txt"
        trace_path = output_dir / f"{stem_prefix}_trace.txt"

        rearranged_path.write_text(
            ParserRearranger.format_rearranged_source(output.rearrangement.rearranged_lines),
            encoding="utf-8",
        )
        obj_path.write_text(cls.format_object_program(output), encoding="utf-8")
        trace_path.write_text(cls.format_trace_file(output), encoding="utf-8")

        return {
            "rearranged": rearranged_path,
            "obj": obj_path,
            "trace": trace_path,
        }
