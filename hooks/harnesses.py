import argparse
from enum import Enum, auto
from typing import NamedTuple, NoReturn, override


class OutputShape(Enum):
    CLAUDE = auto()
    CURSOR = auto()


class ReplyHistory(Enum):
    TRANSCRIPT = auto()
    EVENTS = auto()


class Harness(NamedTuple):
    model_names: dict[str, str]
    output_shape: OutputShape
    reply_history: ReplyHistory = ReplyHistory.EVENTS


HARNESSES = {
    "claude": Harness(
        model_names={
            "cheap": "Haiku",
            "fast": "Sonnet",
            "strong": "Opus",
            "lead": "Fable",
        },
        output_shape=OutputShape.CLAUDE,
        reply_history=ReplyHistory.TRANSCRIPT,
    ),
    "codex": Harness(
        model_names={"fast": "Luna", "strong": "Sol", "lead": "Astra"},
        output_shape=OutputShape.CLAUDE,
    ),
    "cursor": Harness(
        model_names={
            "fast": "Sonnet or Luna",
            "strong": "Opus or Sol",
            "lead": "Fable or Astra",
        },
        output_shape=OutputShape.CURSOR,
    ),
}


def harness_named(name: str) -> Harness:
    try:
        return HARNESSES[name]
    except KeyError:
        raise argparse.ArgumentTypeError(f"unknown harness: {name}") from None


class QuietArgumentParser(argparse.ArgumentParser):
    @override
    def error(self, message: str) -> NoReturn:
        raise ValueError(message)


def harness_parser() -> QuietArgumentParser:
    parser = QuietArgumentParser(add_help=False)
    parser.add_argument("--harness", type=harness_named, default=HARNESSES["claude"])
    return parser
