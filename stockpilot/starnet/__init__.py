"""StarNet integration: an optional, shadow-only news check on paper buys.

StarNet (https://starnetos.com) is a separate desktop app that runs AI agents. Its sidecar serves an
OpenAI-compatible HTTP API on 127.0.0.1 (`/v1/*`, see StarNet's docs/OPENAI_COMPAT.md). StockPilot sends one
research task per distinct paper buy candidate and records the agent's KEEP / SKIP / UNKNOWN answer. The answer
never changes an order: StockPilot keeps sole control of Alpaca.
"""
