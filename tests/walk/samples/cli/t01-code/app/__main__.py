import sys

from version import VERSION

HELP = "用法：supplies --help | --version"


def main(args):
    print(f"supplies {VERSION}" if args == ["--version"] else HELP)
    return 0 if args in ([], ["--help"], ["--version"]) else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
