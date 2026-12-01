"""LLM judges (optional, `--judge`): DeepEval G-Eval for the quality of the root-cause explanation, and Ragas
faithfulness / context relevance where retrieval (runbooks) is used.

Judges use a local model through Ollama's OpenAI-compatible endpoint by default, so judging costs nothing and
sends no data out. They complement the deterministic metrics; they never replace them.
"""

import logging
import os
from typing import Any

log = logging.getLogger("aegisops.eval")

os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "YES")


def _openai_client(base_url: str, async_: bool = False) -> Any:
    from openai import AsyncOpenAI, OpenAI  # noqa: PLC0415

    cls = AsyncOpenAI if async_ else OpenAI
    return cls(base_url=base_url, api_key=os.environ.get("JUDGE_API_KEY", "ollama"))


def deepeval_judge(model: str, base_url: str) -> Any:
    from deepeval.models import DeepEvalBaseLLM  # noqa: PLC0415

    class OllamaJudge(DeepEvalBaseLLM):  # type: ignore[misc,no-untyped-call,unused-ignore]
        def __init__(self) -> None:
            self.client = _openai_client(base_url)
            self.aclient = _openai_client(base_url, async_=True)

        def load_model(self) -> Any:
            return self.client

        def get_model_name(self) -> str:
            return f"ollama:{model}"

        def generate(self, prompt: str, *_: Any, **__: Any) -> str:
            r = self.client.chat.completions.create(
                model=model, messages=[{"role": "user", "content": prompt}], temperature=0
            )
            return str(r.choices[0].message.content)

        async def a_generate(self, prompt: str, *_: Any, **__: Any) -> str:
            r = await self.aclient.chat.completions.create(
                model=model, messages=[{"role": "user", "content": prompt}], temperature=0
            )
            return str(r.choices[0].message.content)

    return OllamaJudge()


async def judge(
    results: list[dict[str, Any]], model: str = "qwen3:14b", base_url: str = "http://127.0.0.1:11434/v1"
) -> dict[str, float | None]:
    """Each item: {"incident", "expected", "explanation", "contexts": [runbook excerpts], "evidence": [summaries]}."""
    from deepeval.metrics import GEval  # noqa: PLC0415
    from deepeval.test_case import LLMTestCase, SingleTurnParams  # noqa: PLC0415
    from ragas.llms import llm_factory  # noqa: PLC0415
    from ragas.metrics.collections import ContextRelevance, Faithfulness  # noqa: PLC0415

    geval = GEval(
        name="RCA explanation correctness",
        criteria="The actual output explains the incident's root cause. It is correct when it names the same cause as the "
                 "expected output, supports it with concrete evidence, and invents no facts.",
        evaluation_params=[SingleTurnParams.INPUT, SingleTurnParams.ACTUAL_OUTPUT, SingleTurnParams.EXPECTED_OUTPUT],
        model=deepeval_judge(model, base_url), async_mode=False,
    )  # fmt: skip
    ragas_llm = llm_factory(model, provider="openai", client=_openai_client(base_url, async_=True))
    faith, relevance = Faithfulness(llm=ragas_llm), ContextRelevance(llm=ragas_llm)
    g, f, r = [], [], []
    for item in results:
        case = LLMTestCase(
            input=item["incident"],
            actual_output=item["explanation"] or "no explanation",
            expected_output=item["expected"],
        )
        try:
            geval.measure(case)
            g.append(float(geval.score or 0))
        except Exception as exc:  # a judge failure is recorded as missing, not as a zero
            log.warning("G-Eval failed", extra={"error": str(exc)})
        if item["contexts"]:
            try:
                f.append(float((await faith.ascore(user_input=item["incident"], response=item["explanation"],
                                                    retrieved_contexts=item["contexts"] + item["evidence"])).value))  # fmt: skip
                r.append(
                    float(
                        (await relevance.ascore(user_input=item["incident"], retrieved_contexts=item["contexts"])).value
                    )
                )
            except Exception as exc:
                log.warning("Ragas failed", extra={"error": str(exc)})

    def mean(xs: list[float]) -> float | None:
        return round(sum(xs) / len(xs), 4) if xs else None

    return {"geval_rca_correctness": mean(g), "rag_faithfulness": mean(f), "rag_relevance": mean(r)}
