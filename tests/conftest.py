"""Shared pytest fixtures."""

from __future__ import annotations

import os

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("UPLOAD_BACKEND", "dummy")
