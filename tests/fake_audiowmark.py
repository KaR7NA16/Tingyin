import json
import os
import sys
from pathlib import Path

LOG = Path(os.environ["AUDIOWMARK_LOG"])


def main():
    args = sys.argv[1:]
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(args, ensure_ascii=False) + "\n")
    if os.environ.get("AUDIOWMARK_FAIL") == "1":
        print("unsupported format", file=sys.stderr)
        return 1
    command = args[0]
    if command == "gen-key":
        destination = Path(positionals(args)[0])
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text("test-key", encoding="utf-8")
        return 0
    if command == "add":
        output = Path(positionals(args)[1])
        output.write_text("wav", encoding="utf-8")
        return 0
    if command == "get":
        payload = Path(os.environ["AUDIOWMARK_GET_JSON"]).read_text(encoding="utf-8")
        Path(option(args, "--json")).write_text(payload, encoding="utf-8")
        return 0
    print("unknown command", file=sys.stderr)
    return 1


def positionals(args):
    values = []
    skip = False
    for token in args[1:]:
        if skip:
            skip = False
            continue
        if token in {"--strength", "--key", "--json", "--name"}:
            skip = True
            continue
        values.append(token)
    return values


def option(args, name):
    return args[args.index(name) + 1]


if __name__ == "__main__":
    sys.exit(main())
