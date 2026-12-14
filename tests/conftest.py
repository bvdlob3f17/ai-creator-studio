"""Shared pytest configuration: keep legacy feature tests focused without JWT boilerplate."""
from __future__ import annotations
import os

os.environ.setdefault("ACS_TEST_BYPASS_AUTH", "1")
