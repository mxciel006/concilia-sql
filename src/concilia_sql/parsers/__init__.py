"""Readers that validate input files before anything reaches the database."""

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class FileProblem:
    message: str
    line: int | None = None

    def __str__(self) -> str:
        return f"Linha {self.line}: {self.message}" if self.line else self.message


class InvalidFileError(ValueError):
    """A file that must be rejected, with every problem found in it."""

    def __init__(self, problems: Sequence[FileProblem]) -> None:
        self.problems = tuple(problems)
        super().__init__("\n".join(str(problem) for problem in self.problems))
