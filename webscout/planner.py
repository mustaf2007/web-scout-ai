from __future__ import annotations
import json
import os
from .models import ExtractionPlan


def build_plan(goal: str, model_name: str | None = None) -> tuple[ExtractionPlan, str]:
    """Use optional HF inference to suggest a constrained extraction plan.

    Model output is parsed as JSON and validated. No generated code is executed.
    """
    token = os.getenv("HF_TOKEN")
    if not token:
        return ExtractionPlan(goal=goal), "Deterministic defaults (no HF_TOKEN configured)"
    try:
        from huggingface_hub import InferenceClient
        client = InferenceClient(api_key=token)
        model = model_name or os.getenv("HF_MODEL", "Qwen/Qwen2.5-7B-Instruct")
        prompt = (
            "Return only JSON with keys fields and css_selectors. fields may contain only "
            "title, description, headings, text, links, tables, canonical, meta. "
            "css_selectors must map concise field names to CSS selectors. "
            f"User's extraction goal: {goal[:1500]}"
        )
        response = client.chat_completion(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=500,
            temperature=0.1,
        )
        content = response.choices[0].message.content or ""
        start, end = content.find("{"), content.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("Model did not return a JSON object")
        data = json.loads(content[start:end + 1])
        return ExtractionPlan(goal=goal, fields=data.get("fields", []), css_selectors=data.get("css_selectors", {})), f"Hugging Face model: {model}"
    except Exception as exc:
        return ExtractionPlan(goal=goal), f"AI planner unavailable; deterministic defaults used ({type(exc).__name__})"
