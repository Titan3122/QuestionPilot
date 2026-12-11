"""Amazon Bedrock calls: embeddings (Titan Text Embeddings v2) and answer generation (Amazon Nova Pro via Converse; any Converse model works)."""
import json

import boto3
from botocore.config import Config

from .config import env

_rt = None


def runtime():
    global _rt
    if _rt is None:
        _rt = boto3.client("bedrock-runtime", config=Config(retries={"max_attempts": 10, "mode": "adaptive"}))  # rides out per-minute quotas
    return _rt


def embed(text: str) -> list:
    body = {"inputText": text[:8000], "dimensions": 1024, "normalize": True}
    res = runtime().invoke_model(modelId=env("EMBED_MODEL_ID", "amazon.titan-embed-text-v2:0"), body=json.dumps(body),
                                 contentType="application/json", accept="application/json")
    return json.loads(res["body"].read())["embedding"]


def converse(system: str, user: str, max_tokens=700) -> str:
    res = runtime().converse(modelId=env("LLM_MODEL_ID", "us.amazon.nova-pro-v1:0"),
                             system=[{"text": system}],
                             messages=[{"role": "user", "content": [{"text": user}]}],
                             inferenceConfig={"maxTokens": max_tokens, "temperature": 0})
    return "".join(b.get("text", "") for b in res["output"]["message"]["content"])


def model_id() -> str:
    return env("LLM_MODEL_ID", "us.amazon.nova-pro-v1:0")


def converse_tool(system: str, user: str, tool: dict, max_tokens=800) -> dict:
    """Structured output through Converse tool use: the model must call `tool` (name, description, schema).
    Returns {"input": dict | None, "usage": {"inputTokens", "outputTokens"}, "model_id": str}.
    input is None when the reply holds no valid tool call; callers treat that as zero confidence."""
    tool_config = {"tools": [{"toolSpec": {"name": tool["name"], "description": tool["description"],
                                           "inputSchema": {"json": tool["schema"]}}}],
                   "toolChoice": {"tool": {"name": tool["name"]}}}
    kwargs = dict(modelId=model_id(), system=[{"text": system}], messages=[{"role": "user", "content": [{"text": user}]}],
                  inferenceConfig={"maxTokens": max_tokens, "temperature": 0}, toolConfig=tool_config)
    try:
        res = runtime().converse(**kwargs)
    except Exception as e:  # some models accept only "any" as tool choice
        if "toolChoice" not in str(e) and "tool choice" not in str(e).lower():
            raise
        kwargs["toolConfig"] = {**tool_config, "toolChoice": {"any": {}}}
        res = runtime().converse(**kwargs)
    usage = res.get("usage", {})
    data = None
    for block in res.get("output", {}).get("message", {}).get("content", []):
        tu = block.get("toolUse")
        if tu and tu.get("name") == tool["name"] and isinstance(tu.get("input"), dict):
            data = tu["input"]
            break
    return {"input": data, "usage": {"inputTokens": int(usage.get("inputTokens", 0)), "outputTokens": int(usage.get("outputTokens", 0))},
            "model_id": model_id()}
