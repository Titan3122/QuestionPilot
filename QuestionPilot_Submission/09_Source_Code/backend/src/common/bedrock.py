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
