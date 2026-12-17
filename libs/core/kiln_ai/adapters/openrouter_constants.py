"""OpenRouter facts that more than one Kiln client needs.

Kiln calls OpenRouter through LiteLLM for chat models and through its own client for
decision models. Both send the same app attribution headers.
"""

# OpenRouter's app attribution headers: they credit Kiln on OpenRouter's app rankings.
OPENROUTER_ATTRIBUTION_HEADERS: dict[str, str] = {
    "HTTP-Referer": "https://kiln.tech/openrouter",
    "X-Title": "KilnAI",
}
