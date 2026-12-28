"""What the research tells while it works."""

from collections.abc import Callable

from app.research.agents.goals import Goal
from app.research.memory.notes import ResearchBatch, SearchAttempt, SourceRead

from .limits import UsageUpdate

Update = str | Goal | ResearchBatch | SearchAttempt | SourceRead | UsageUpdate
Progress = Callable[[Update], None]
