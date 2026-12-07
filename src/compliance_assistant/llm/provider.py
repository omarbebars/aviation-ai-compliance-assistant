"""One OpenAI-compatible client for all providers: OpenAI, Groq and Gemini all expose the same API.

Switch with LLM_PROVIDER in .env; override the model with LLM_MODEL.
"""

import os
import warnings
from functools import cache
from pathlib import Path

from dotenv import load_dotenv
from langsmith.wrappers import wrap_openai
from openai import OpenAI
from pydantic import BaseModel

load_dotenv(Path(__file__).resolve().parents[3] / ".env")
# wrap_openai serialises parse() responses whose `parsed` field is typed None: harmless noise
warnings.filterwarnings("ignore", message="Pydantic serializer warnings")

PROVIDERS = {  # name: (base_url, key env var, default model)
    "openai": (None, "OPENAI_API_KEY", "gpt-5.4-mini"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "llama-3.3-70b-versatile"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY",
               "gemini-2.5-flash"),
}


@cache
def _client() -> tuple[OpenAI, str]:
    name = os.getenv("LLM_PROVIDER", "openai")
    base_url, key_var, default_model = PROVIDERS[name]
    # wrap_openai logs each call (tokens, cost, latency) to LangSmith when LANGSMITH_TRACING=true
    client = wrap_openai(OpenAI(base_url=base_url, api_key=os.environ[key_var]))
    return client, os.getenv("LLM_MODEL") or default_model


def structured[T: BaseModel](schema: type[T], system: str, user: str) -> T:
    """One LLM call whose answer is parsed into `schema`."""
    client, model = _client()
    resp = client.chat.completions.parse(
        model=model,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        response_format=schema,
    )
    parsed = resp.choices[0].message.parsed
    if parsed is None:
        raise RuntimeError(f"LLM refused or returned no parseable output: {resp.choices[0].message}")
    return parsed
