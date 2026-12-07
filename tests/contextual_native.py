#!/usr/bin/env python3
"""Native compiler feasibility tests; no source rewriting or provider calls."""
import argparse
import pathlib
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent / 'contextual'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--compiler', required=True)
    args = parser.parse_args()
    compiler = str(pathlib.Path(args.compiler).resolve())
    expected = {
        'template_collision': b' \nI\n  \nII\n',
        'rebinding': b' \nI\n  \nII\n   \nVII\n',
        'realign': b' \nX\n \nI\n  \nXX\n  \nII\n \nX\n \nI\n',
        'overload': b' \nV\n  \nIX\n',
        'keywords': b'',
        'contexts': b'   \nIII\n  \nII\n  \nIV\n  \nII\n \nI\n',
    }
    with tempfile.TemporaryDirectory(prefix='intercaller-contextual-') as temp:
        root = pathlib.Path(temp)
        forms = [
            'ENTER OCPP', 'ATTUNE LCD', 'ASSUME NORMAL', 'ADDRESS #5',
            'CHIME OK', 'ANNOUNCE STATUS', 'WITHIN OCPP ANNOUNCE STATUS',
            'THROUGH ANDROID ANNOUNCE SUMMARY', 'AS SIMULATION CHIME ERROR',
            'AT #5 ANNOUNCE STATUS',
            'WITHIN OCPP THROUGH LCD AT #5 ANNOUNCE STATUS',
        ]
        for index, form in enumerate(forms):
            name = f'form{index}'
            source = f'DO CREATE (10) {form}\nDO {form}\nPLEASE GIVE UP\n(10) DO RESUME #1\n'
            (root / (name + '.i')).write_text(source, encoding='ascii')
            subprocess.run([compiler, '-a', '-b', name + '.i'], cwd=root,
                           check=True, timeout=60, capture_output=True)
            result = subprocess.run([str(root / name)], cwd=root, check=True,
                                    timeout=10, capture_output=True)
            if result.stdout or result.stderr:
                raise AssertionError(f'{form}: unexpected output')
            print(f'{form}: PASS')
        for name, output in expected.items():
            (root / (name + '.i')).write_bytes((ROOT / (name + '.i')).read_bytes())
            subprocess.run([compiler, '-a', '-b', name + '.i'], cwd=root,
                           check=True, timeout=60, capture_output=True)
            result = subprocess.run([str(root / name)], cwd=root, check=True,
                                    timeout=10, capture_output=True)
            if result.stdout != output or result.stderr:
                raise AssertionError(f'{name}: stdout={result.stdout!r}, stderr={result.stderr!r}')
            print(f'{name}: PASS')
        # Link the unchanged native caller and explicitly selected synthetic library.
        # No parser, source substitutions, autoload, or provider dispatch.
        library = ROOT.parent.parent / 'contextual' / 'synthetic-domain.i'
        agent = b' \nX\n \nI\n'
        ocpp = b'  \nXX\n  \nII\n'
        callers = {
            'domain_library': agent + ocpp + agent + ocpp + agent + ocpp + agent + agent + agent,
            'domain_library_reverse': ocpp + agent + ocpp + agent + agent,
        }
        for name, golden in callers.items():
            source = (ROOT / (name + '.i')).read_bytes() + library.read_bytes()
            (root / (name + '.i')).write_bytes(source)
            subprocess.run([compiler, '-a', '-b', name + '.i'], cwd=root,
                           check=True, timeout=60, capture_output=True)
            for _ in range(2):
                result = subprocess.run([str(root / name)], cwd=root, check=True,
                                        timeout=10, capture_output=True)
                if result.stdout != golden or result.stderr:
                    raise AssertionError(f'{name}: stdout={result.stdout!r}, stderr={result.stderr!r}')
            print(f'{name}: PASS')


if __name__ == '__main__':
    main()
