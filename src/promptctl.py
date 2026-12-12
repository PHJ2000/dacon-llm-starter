import sys

from cliproom.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["prompts", *sys.argv[1:]]))
