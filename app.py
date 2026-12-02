"""Run the local workspace or audit a public website from the terminal."""
import argparse
import sys
import webbrowser
from pathlib import Path

from audit import run
from webui import serve


def open_workspace(address):
    print(address, flush=True)
    webbrowser.open(address)


def main():
    parser = argparse.ArgumentParser(description="Global Site GEO Audit")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--web", action="store_true", help="Open the local workspace (default)")
    mode.add_argument("--url", help="Audit this public HTTP(S) website")
    parser.add_argument("--out", type=Path, default=Path.home() / "Documents" / "Global Site Audits")
    parser.add_argument("--market", default="", help="Market or language label in the report")
    parser.add_argument("--no-render", action="store_true", help="Read initial HTML only")
    parser.add_argument("--screenshots", action="store_true", help="Capture rendered evidence")
    parser.add_argument("--observations", type=Path, help="CSV of observed AI answers")
    parser.add_argument("--api-question", default="", help="Send one optional question to the OpenAI API")
    args = parser.parse_args()
    if args.no_render and args.screenshots:
        parser.error("--screenshots requires rendering")
    if args.url is None:
        serve(args.out, opened=open_workspace)
        return
    try:
        result = run(args.url, args.out, lambda *parts: print(*parts, flush=True),
                     render=not args.no_render, shots=args.screenshots,
                     market=args.market, ai=bool(args.api_question),
                     question=args.api_question, observations=args.observations)
    except (ValueError, OSError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
    print(result)


if __name__ == "__main__":
    main()
