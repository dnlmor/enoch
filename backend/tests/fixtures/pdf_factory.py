"""Builds small, valid PDFs in memory so tests need no binary fixture files."""

from app.evaluation.simple_pdf import make_pdf

__all__ = ["make_pdf"]
