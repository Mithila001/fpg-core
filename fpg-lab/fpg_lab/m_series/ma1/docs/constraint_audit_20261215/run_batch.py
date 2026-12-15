"""Execute a declared case list serially; preserve failures and all command lines."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[5]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('manifest', type=Path)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    ledger_path = args.manifest.with_suffix('.ledger.jsonl')
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    # Prefer the normal installed project environments. The retained research
    # dependency directory is a local fallback, never a package dependency.
    paths = [str(REPO/'src'), str(REPO/'fpg-lab')]
    fallback = HERE.parent/'_research_work'/'deps'
    if fallback.is_dir():
        paths.insert(0,str(fallback))
    env['PYTHONPATH'] = os.pathsep.join(paths)
    for case in manifest:
        output = HERE/'runs'/case['id']
        if (output/'result.json').exists():
            previous=json.loads((output/'result.json').read_text())
            for key,value in case.items():
                if key=='id':
                    continue
                got=previous['arguments'].get(key)
                if key in {'snapshot','refine_from','pin_result'}:
                    equal=got is not None and Path(got).resolve()==(HERE/value).resolve()
                else:
                    equal=got==value
                if not equal:
                    raise ValueError(f'Existing result has different {key}: {case["id"]}; use a fresh ID')
            for name,expected in previous.get('variant_source_sha256',{}).items():
                if hashlib.sha256((HERE/name).read_bytes()).hexdigest()!=expected:
                    raise ValueError(f'Candidate source changed: {case["id"]}; use a fresh ID')
            print(json.dumps({'id':case['id'],'status':'already_recorded'}),flush=True)
            continue
        command = [sys.executable,str(HERE/'benchmark.py'),'--output',str(output)]
        for key,value in case.items():
            if key=='id':
                continue
            if key in {'snapshot','refine_from','pin_result'}:
                value = str(HERE/value)
            command.extend(['--'+key.replace('_','-'),str(value)])
        start=perf_counter()
        process=subprocess.run(command,cwd=REPO,env=env,capture_output=True,text=True)
        record={'id':case['id'],'command':command,'exit_code':process.returncode,
                'process_wall_seconds':perf_counter()-start,
                'stdout':process.stdout,'stderr':process.stderr}
        with ledger_path.open('a') as f:
            f.write(json.dumps(record)+'\n')
        print(json.dumps(record),flush=True)
        # An invalid candidate or input should be investigated before consuming
        # the remaining measured budget, while retaining the failure record.
        if process.returncode:
            return process.returncode
    return 0


if __name__=='__main__':
    raise SystemExit(main())
