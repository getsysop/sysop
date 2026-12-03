from google.genai import types

# ok: llm-cost-abuse — max_output_tokens present
types.GenerateContentConfig(max_output_tokens=2048)

# ok: llm-cost-abuse — max_output_tokens present with other kwargs
types.GenerateContentConfig(temperature=0.1, max_output_tokens=4096)

# ok: llm-cost-abuse — type annotation, not a constructor call
def foo(config: types.GenerateContentConfig) -> None:
    pass

# ok: llm-cost-abuse — a bound held in a name
types.GenerateContentConfig(max_output_tokens=MAX_TOKENS)

# ok: llm-cost-abuse — the bare-name constructor with a bound
GenerateContentConfig(max_output_tokens=2048)

# ok: llm-cost-abuse — aliased module with a bound
from google.genai import types as gt
gt.GenerateContentConfig(max_output_tokens=2048)

# ok: llm-cost-abuse — dict config with the bound
client.models.generate_content(model=m, contents=x, config={"max_output_tokens": 2048})

# ok: llm-cost-abuse — dict config, bound held in a name, among other keys
client.models.generate_content_stream(model=m, contents=x, config={"temperature": 0.2, "max_output_tokens": LIMIT})

# ok: llm-cost-abuse — config held in a name; a constructor that built it is checked there
client.models.generate_content(model=m, contents=x, config=cfg)

# ok: llm-cost-abuse — the SDK's camelCase spelling, as a key and as a keyword
client.models.generate_content(model=m, contents=x, config={"maxOutputTokens": 512})
gt.GenerateContentConfig(maxOutputTokens=256)

# ok: llm-cost-abuse — a spread dict carrying its own bound
client.models.generate_content(model=m, contents=x, config={**base, "max_output_tokens": 5})

# ok: llm-cost-abuse — a bounded config that holds a nested dict
client.models.generate_content(model=m, contents=x, config={"max_output_tokens": 5, "response_schema": {"type": "object"}})
client.models.generate_content(model=m, contents=x, config=types.GenerateContentConfig(max_output_tokens=100, response_schema={"type": "object"}))

# ok: llm-cost-abuse — a spread dict and the bare constructor, camelCase
client.models.generate_content(model=m, contents=x, config={**base, "maxOutputTokens": 5})
GenerateContentConfig(maxOutputTokens=5)
