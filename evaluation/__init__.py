"""Offline evaluation contracts for the BUFS assistant."""

import os

from .schemas import EvaluationCase, EvaluationReview, EvaluationRun

__all__ = ['EvaluationCase', 'EvaluationReview', 'EvaluationRun']

# The terms of Brave forbid using its results to evaluate or improve an AI, so no evaluation searches the web outside BUFS.
os.environ['BRAVE_SEARCH_API_KEY'] = ''
