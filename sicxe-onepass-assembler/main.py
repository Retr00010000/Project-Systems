import argparse
from pathlib import Path
import sys

from sicxe.one_pass_engine import OnePassAssembler
from sicxe.trace_reporter import TraceReporter


def main() -> int:
    parser = argparse.ArgumentParser(description="One-Pass SIC/XE Assembler")
    parser.add_argument("input_file", nargs="?", default="TESTFW.txt", help="Input SIC/XE file")
    parser.add_argument("--gui", action="store_true", help="Open graphical interface")
    args = parser.parse_args()

    input_path = Path(args.input_file)

    if args.gui:
        from sicxe.gui_app import launch_gui

        launch_gui(initial_file=input_path if input_path.exists() else None)
        return 0

    if not input_path.exists():
        print(f"Error: file not found: {input_path}", file=sys.stderr)
        return 1

    output = OnePassAssembler(print_errors_to_console=True).assemble_text(
        input_path.read_text(encoding="utf-8")
    )

    prefix = "TESTFW_student" if input_path.stem.upper() == "TESTFW" else f"{input_path.stem}_student"
    written = TraceReporter.write_deliverables(output, input_path.parent, stem_prefix=prefix)

    print(f"Rearranged : {written['rearranged']}")
    print(f"Object     : {written['obj']}")
    print(f"Trace      : {written['trace']}")
    return 0 if not output.all_errors else 2


if __name__ == "__main__":
    sys.exit(main())
