"""The stability experiment (M9.4): gates whether Approach D's accuracy numbers (M9.5) can be
trusted at all. See `metrics.py` and `services/analyzers/llm/DESIGN.md`."""

from .metrics import StabilityReport, WindowStability, measure_stability

__all__ = ["StabilityReport", "WindowStability", "measure_stability"]
