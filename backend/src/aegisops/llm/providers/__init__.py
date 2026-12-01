"""One module per model provider. Each implements `LLMProvider` (llm/base.py) and is registered in
llm/router.py. To add a provider: copy ollama.py, implement `available()` and `complete()`, register it."""
