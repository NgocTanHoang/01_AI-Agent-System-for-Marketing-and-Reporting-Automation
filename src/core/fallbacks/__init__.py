from src.core.fallbacks.analyst_fallback import get_data_analyst_fallback
from src.core.fallbacks.market_fallback import get_market_research_fallback
from src.core.fallbacks.campaign_fallback import get_campaign_performance_fallback
from src.core.fallbacks.product_fallback import get_product_strategy_fallback
from src.core.fallbacks.creative_fallback import get_creative_researcher_fallback
from src.core.fallbacks.insight_fallback import get_insight_synthesizer_fallback
from src.core.fallbacks.recommendations_fallback import get_recommendations_fallback
from src.core.fallbacks.document_fallback import get_document_fallback

__all__ = [
    "get_data_analyst_fallback",
    "get_market_research_fallback",
    "get_campaign_performance_fallback",
    "get_product_strategy_fallback",
    "get_creative_researcher_fallback",
    "get_insight_synthesizer_fallback",
    "get_recommendations_fallback",
    "get_document_fallback",
]
