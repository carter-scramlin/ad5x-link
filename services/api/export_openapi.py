"""Generate the checked-in API contract without reaching a printer or database."""
import argparse
import json
from pathlib import Path
from services.api.app import create_app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(create_app().openapi(), indent=2) + '\n')


if __name__ == '__main__':
    main()
