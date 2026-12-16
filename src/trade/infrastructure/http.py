"""Shared opener for outbound HTTP requests."""

from urllib.request import build_opener

OPENER = build_opener()
