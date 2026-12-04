"""Build the documented single-file Orca side-load bundle reproducibly."""
import argparse
import hashlib
from pathlib import Path
import zipfile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=Path(__file__).parent / 'dist')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    root = Path(__file__).parent
    bundle = args.output / 'ad5x-link-orca-0.1.0.dev0.zip'
    with zipfile.ZipFile(bundle, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, source in [('ad5x-link/ad5x_link.py', root / 'ad5x_link.py'), ('INSTALL.md', root / 'README.md')]:
            entry = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, source.read_bytes())
    digest = hashlib.sha256(bundle.read_bytes()).hexdigest()
    (args.output / 'SHA256SUMS').write_text(f'{digest}  {bundle.name}\n')
    print(bundle.resolve())
    print(digest)


if __name__ == '__main__':
    main()
