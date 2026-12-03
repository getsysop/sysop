from google.genai import types

# ruleid: llm-cost-abuse
types.GenerateContentConfig(temperature=0.1)

# ruleid: llm-cost-abuse
types.GenerateContentConfig()

# ruleid: llm-cost-abuse
GenerateContentConfig(temperature=0.1)

# ruleid: llm-cost-abuse — present, but None is no bound
types.GenerateContentConfig(max_output_tokens=None)

# ruleid: llm-cost-abuse — None among other kwargs
types.GenerateContentConfig(temperature=0.1, max_output_tokens=None)

# ruleid: llm-cost-abuse — the bare-name constructor, None
GenerateContentConfig(max_output_tokens=None)

# The constructor through an aliased module.
import google.genai.types as _gtypes
from google.genai import types as gt

# ruleid: llm-cost-abuse — aliased module, kwargs dict (the bound cannot be seen through **)
_gtypes.GenerateContentConfig(**config_kwargs)

# ruleid: llm-cost-abuse — aliased module, no bound
gt.GenerateContentConfig(temperature=0.1)

# ruleid: llm-cost-abuse — aliased module, None
gt.GenerateContentConfig(max_output_tokens=None)

# An inline config dict at the call.
# ruleid: llm-cost-abuse — dict config without the bound
client.models.generate_content(model=m, contents=x, config={"temperature": 0.2})

# ruleid: llm-cost-abuse — the async client
client.aio.models.generate_content(model=m, contents=x, config={"temperature": 0.2})

# ruleid: llm-cost-abuse — the streaming call
client.models.generate_content_stream(model=m, contents=x, config={"temperature": 0.2})

# ruleid: llm-cost-abuse — dict config, None among other keys
client.models.generate_content(model=m, contents=x, config={"temperature": 0.2, "max_output_tokens": None})

# ruleid: llm-cost-abuse — streaming dict config, None
client.models.generate_content_stream(model=m, contents=x, config={"max_output_tokens": None})

# ruleid: llm-cost-abuse — a spread dict without the bound
client.models.generate_content(model=m, contents=x, config={**base, "temperature": 0.2})

# ruleid: llm-cost-abuse — an unbounded config that holds a nested dict
client.models.generate_content(model=m, contents=x, config={"temperature": 0, "response_schema": {"type": "object"}})

# ruleid: llm-cost-abuse — camelCase None, constructor
gt.GenerateContentConfig(maxOutputTokens=None)

# ruleid: llm-cost-abuse — camelCase None, bare constructor
GenerateContentConfig(maxOutputTokens=None)

# ruleid: llm-cost-abuse — camelCase None, dict
client.models.generate_content(model=m, contents=x, config={"maxOutputTokens": None})

# ruleid: llm-cost-abuse — spread dict, None
client.models.generate_content(model=m, contents=x, config={**base, "max_output_tokens": None})

# ruleid: llm-cost-abuse — streaming, spread dict, camelCase None
client.models.generate_content_stream(model=m, contents=x, config={**base, "maxOutputTokens": None})
