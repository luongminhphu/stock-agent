"""stats segment: pure statistics over historical prices (no I/O, no other src segment).

Public API:
    PriceFrame                          (frame)
    CorporateAction, CorporateActionKind, DataWarning, adjust_prices, cross_check  (adjust)
    FundamentalSnapshot, PitFundamentals (pit)
    Condition, EvalContext, parse_condition, condition_to_json and the condition models
    conditional_returns, Universe, DEFAULT_HORIZONS (returns)
    ConditionalReturns, HorizonStats, Distribution (report)
    find_forbidden, check_plain_language, ForbiddenLanguageError (language)
    Story, StoryInputs, build_stories and the story input models (stories)
"""

from src.stats.adjust import (
    AdjustmentResult,
    CorporateAction,
    CorporateActionKind,
    DataWarning,
    adjust_prices,
    cross_check,
)
from src.stats.conditions import (
    Always,
    And,
    Condition,
    ConditionError,
    DrawdownFromHigh,
    EvalContext,
    MarketRegime,
    Not,
    Or,
    PriceVsMA,
    ReturnOver,
    RsiBand,
    ValuationPercentile,
    VolumeRatio,
    condition_to_json,
    parse_condition,
)
from src.stats.frame import PriceFrame
from src.stats.language import ForbiddenLanguageError, check_plain_language, find_forbidden
from src.stats.momentum import ChaseOutcome, MomentumReport, analyze_momentum, chase_outcomes
from src.stats.pit import FundamentalSnapshot, PitFundamentals
from src.stats.report import ConditionalReturns, Distribution, HorizonStats
from src.stats.returns import DEFAULT_HORIZONS, Universe, conditional_returns
from src.stats.stories import (
    BasisInput,
    Precedent,
    Story,
    StoryEvidence,
    StoryInputs,
    StoryKind,
    build_stories,
)

__all__ = [
    "DEFAULT_HORIZONS",
    "AdjustmentResult",
    "ChaseOutcome",
    "And",
    "Condition",
    "ConditionError",
    "ConditionalReturns",
    "CorporateAction",
    "CorporateActionKind",
    "DataWarning",
    "Distribution",
    "DrawdownFromHigh",
    "EvalContext",
    "ForbiddenLanguageError",
    "FundamentalSnapshot",
    "HorizonStats",
    "MarketRegime",
    "MomentumReport",
    "Not",
    "Or",
    "PitFundamentals",
    "PriceFrame",
    "Always",
    "PriceVsMA",
    "ReturnOver",
    "RsiBand",
    "BasisInput",
    "Precedent",
    "Story",
    "StoryEvidence",
    "StoryInputs",
    "StoryKind",
    "Universe",
    "ValuationPercentile",
    "VolumeRatio",
    "adjust_prices",
    "analyze_momentum",
    "build_stories",
    "chase_outcomes",
    "check_plain_language",
    "condition_to_json",
    "conditional_returns",
    "cross_check",
    "find_forbidden",
    "parse_condition",
]
