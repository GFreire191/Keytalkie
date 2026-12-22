"""Lets the tests import the app's code. Every test file imports this first."""
import logging
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
sys.path.insert(0, str(APP))
logging.disable(logging.CRITICAL)  # some tests make things fail on purpose
