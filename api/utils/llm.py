import os
from openai import OpenAI

_client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

def summarize_financial(text: str) -> dict:
    prompt = (
      "You are a financial analyst. Summarize the following earnings update into:\n"
      "1) Company & period\n2) Headline metrics (rev, EPS, margin)\n"
      "3) Guidance/outlook\n4) Key risks\n5) One-paragraph takeaway.\n"
      "Return strict JSON with keys: company, period, metrics, guidance, risks, takeaway."
    )
    completion = _client.chat.completions.create(
        model=os.getenv("LLM_MODEL", "gpt-4o-mini"),
        temperature=0.0,
        messages=[{"role": "user", "content": prompt + "\n\n---\n" + text[:100_000]}],
    )
    # naive JSON parse from the assistant’s message (add a validator later)
    import json
    msg = completion.choices[0].message.content
    return json.loads(msg)
