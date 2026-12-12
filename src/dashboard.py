import sys

from cliproom.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["web", *sys.argv[1:]]))
