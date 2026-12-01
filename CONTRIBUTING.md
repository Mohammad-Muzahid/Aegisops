# Contributing

1. `make setup`, then work on a branch.
2. Keep each module to one responsibility and keep its header docstring current.
3. Deterministic code where possible; LLM calls only through `aegisops.llm`.
4. Add tests; run `make check` before you push.
5. Conventional commit messages (`feat:`, `fix:`, `docs:`…).
