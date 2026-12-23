from __future__ import annotations

import argparse
import sys
from pathlib import Path

from fpg_lab.foundation.configuration import write_config
from fpg_lab.foundation.json_storage import write_json
from fpg_lab.foundation.settings import DEFAULTS
from fpg_lab.foundation.core_integration.config_codec import (
    CoreConfigCodec,
    CoreConfigurationError,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Validate and export the normalized current Lab starter profile. "
            "This does not regenerate policy from Core defaults."
        )
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULTS / "system_configuration.default.toml",
    )
    parser.add_argument("--name", default="research-default")
    parser.add_argument(
        "--description",
        default=None,
        help=(
            "Optional record description. By default, the installed fpg-core "
            "version and configuration schema version are included."
        ),
    )
    args = parser.parse_args()

    try:
        validated = CoreConfigCodec().default_configuration()
    except CoreConfigurationError as exc:
        print(f"Configuration export failed:\n{exc}", file=sys.stderr)
        raise SystemExit(2) from exc

    schema_version = str(validated.payload["schema_version"])
    description = args.description or (
        f"Lab schema {schema_version} research profile validated with "
        f"fpg-core {validated.fpg_core_version}. Review example setbacks "
        "and room references before non-research use."
    )
    document = {
        "name": args.name,
        "description": description,
        "schema_version": schema_version,
        "configuration_data": validated.payload,
    }
    if args.output.suffix == ".toml":
        write_config(args.output, document)
    elif args.output.suffix == ".json":
        write_json(args.output, document)
    else:
        parser.error("--output must end in .toml or .json")
    print(
        f"Exported validated fpg-core {validated.fpg_core_version} "
        f"schema {schema_version} configuration to {args.output}"
    )


if __name__ == "__main__":
    main()
