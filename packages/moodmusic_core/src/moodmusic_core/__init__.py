"""Pure domain logic shared by the API and offline ML evaluation.

Rules for this package (ADR-004):
- no I/O, no frameworks, no database or network access;
- deterministic functions that the API and offline evaluation both import,
  so offline results describe exactly what production does.
"""

__version__ = "0.1.0"
