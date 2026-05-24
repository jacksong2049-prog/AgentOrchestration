"""Tests for CLI argument validation."""

import argparse
import subprocess
import sys

import pytest

from src.cli.main import non_negative_int


class TestNonNegativeInt:
    """Tests for the non_negative_int validator."""

    def test_zero_is_valid(self):
        assert non_negative_int("0") == 0

    def test_positive_is_valid(self):
        assert non_negative_int("50") == 50
        assert non_negative_int("1") == 1
        assert non_negative_int("999") == 999

    def test_negative_raises(self):
        with pytest.raises(argparse.ArgumentTypeError, match="negative"):
            non_negative_int("-1")
        with pytest.raises(argparse.ArgumentTypeError, match="negative"):
            non_negative_int("-5")
        with pytest.raises(argparse.ArgumentTypeError, match="negative"):
            non_negative_int("-100")

    def test_non_numeric_raises(self):
        with pytest.raises(argparse.ArgumentTypeError, match="invalid int"):
            non_negative_int("abc")


class TestCLILogsTailValidation:
    """Integration tests for --tail validation in the logs subcommand."""

    def test_logs_tail_negative_rejected(self):
        """--tail with a negative value should cause argparse to exit with error."""
        result = subprocess.run(
            [sys.executable, "-m", "src.cli.main", "logs", "agent1", "--tail", "-5"],
            capture_output=True,
            text=True,
        )
        assert result.returncode != 0
        assert "negative" in result.stderr.lower() or "error" in result.stderr.lower()

    def test_logs_tail_zero_accepted(self):
        """--tail 0 should be accepted."""
        result = subprocess.run(
            [sys.executable, "-m", "src.cli.main", "logs", "agent1", "--tail", "0"],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0

    def test_logs_tail_positive_accepted(self):
        """--tail with a positive value should be accepted."""
        result = subprocess.run(
            [sys.executable, "-m", "src.cli.main", "logs", "agent1", "--tail", "100"],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0

    def test_logs_tail_default_works(self):
        """Default --tail value should work without specifying it."""
        result = subprocess.run(
            [sys.executable, "-m", "src.cli.main", "logs", "agent1"],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0
