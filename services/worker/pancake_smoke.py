"""Explicit opt-in real engine smoke; creates only a new blob/job, never sends."""
import argparse
import hashlib
import json
import struct
from pathlib import Path
from services.worker.pancake import Pancake, canonical


def cube_stl():
    vertices = [(0, 0, 0), (5, 0, 0), (5, 5, 0), (0, 5, 0),
                (0, 0, 2), (5, 0, 2), (5, 5, 2), (0, 5, 2)]
    faces = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4),
             (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    raw = b'AD5X Link engine-only smoke; NOT printer approved'.ljust(80, b'\0') + struct.pack('<I', 12)
    for face in faces:
        raw += struct.pack('<12fH', 0, 0, 0, *(v for index in face for v in vertices[index]), 0)
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    worker = Pancake(args.url, Path(args.output))
    document = json.loads(worker.request('GET', '/api/library'))['document']
    printers = [p for p in document['printers'] if p.get('model') == 'Flashforge AD5X']
    if len(printers) != 1:
        raise ValueError('explicit_AD5X_profile_required')
    printer = printers[0]
    selection = {'printer': printer['id'], 'filaments': [printer['slots'][0]['filament']],
                 'slots': [printer['slots'][0]['id']], 'print': printer['process'], 'layerHeight': 0.2}
    snapshot = worker.snapshot(selection, printer['nozzles'][0]['diameter'])
    model = cube_stl()
    result = worker.run(model, 'tiny-engine-only.stl', snapshot)
    directory = worker.root / result['id']
    (directory / 'input.stl').write_bytes(model)
    summary = {k: v for k, v in result.items() if k not in ('preview', 'metadata')}
    summary.update(artifact_path=str(directory / 'result.gcode'), profiles=selection,
                   preview_segments=len(result.get('preview', {}).get('segments', [])),
                   input_sha256=hashlib.sha256(model).hexdigest())
    (directory / 'smoke-summary.json').write_bytes(canonical(summary))
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
