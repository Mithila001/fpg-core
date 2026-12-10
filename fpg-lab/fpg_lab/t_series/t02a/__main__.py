"""Standalone Phase-1 run with request JSON and optional trial settings."""
import argparse
import json
import signal
from pathlib import Path
from threading import Event

from . import storage
from .config import CONFIG_PATH,Settings,read_config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request",required=True,type=Path)
    parser.add_argument("--config",type=Path,default=CONFIG_PATH)
    parser.add_argument("--evaluations",type=int,default=1000)
    parser.add_argument("--seconds",type=float,default=60.)
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--batch-size",type=int,default=16)
    parser.add_argument("--output",type=Path)
    args = parser.parse_args()
    settings = Settings(args.evaluations,args.seconds,args.seed,args.batch_size)
    request = json.loads(args.request.read_text(encoding="utf-8-sig"))
    request = request.get("template_data",request)
    config = read_config(args.config)
    cancel = Event()
    previous = signal.signal(signal.SIGINT,lambda *_:cancel.set())
    try:
        from .runner import run
        path = storage.create(args.output)
        result = run(request,config,settings,path=path,cancel=cancel,
                     provenance={"request_file":str(args.request),"config_file":str(args.config)})
    finally:
        signal.signal(signal.SIGINT,previous)
    print(json.dumps({k:result.get(k) for k in ("status","stop_reason","evaluated","passed",
        "provisional","best_score","coverage","passing_cells","elapsed","error")},indent=2))
    print(f"Results: {path}")
    return 130 if result["status"]=="cancelled" else int(result["status"]=="failed")


if __name__=="__main__":
    raise SystemExit(main())
