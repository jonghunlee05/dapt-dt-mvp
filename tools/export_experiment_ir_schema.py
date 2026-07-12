#!/usr/bin/env python3
"""Export or verify the versioned Experiment IR JSON Schema."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.schemas.experiment_ir import EXPERIMENT_IR_SCHEMA_VERSION, ExperimentIR


ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = (
    ROOT
    / "benchmarks"
    / "battery_mvp"
    / "schema"
    / f"experiment-ir.v{EXPERIMENT_IR_SCHEMA_VERSION}.schema.json"
)


def render_schema() -> str:
    schema = ExperimentIR.model_json_schema(mode="validation")
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = (
        f"https://dapt.local/schema/experiment-ir/v{EXPERIMENT_IR_SCHEMA_VERSION}.schema.json"
    )
    return json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--check",
        action="store_true",
        help="Fail when the committed schema does not match the Pydantic model.",
    )
    args = parser.parse_args()
    rendered = render_schema()

    if args.check:
        if not SCHEMA_PATH.exists() or SCHEMA_PATH.read_text(encoding="utf-8") != rendered:
            raise SystemExit("Experiment IR JSON Schema is out of date.")
        print(f"schema={SCHEMA_PATH.relative_to(ROOT)} status=ok")
        return

    SCHEMA_PATH.write_text(rendered, encoding="utf-8")
    print(f"schema={SCHEMA_PATH.relative_to(ROOT)} status=written")


if __name__ == "__main__":
    main()
