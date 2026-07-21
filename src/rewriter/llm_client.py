"""
LLM client — unified wrapper for local Ollama and cloud OpenAI-compatible APIs.

Supports:
- Ollama (local, free) — primary
- DeepSeek API (cloud, cheap) — first fallback
- OpenAI-compatible API (cloud) — second fallback
- Mock mode — ultimate fallback when no backend is available

Convenience entry:
    generate(prompt, system_prompt) → str

Usage:
    from src.rewriter.llm_client import generate, get_llm_client

    text = generate("Rewrite this copy...", "You are a copywriter.")
"""

import json
import os
from abc import ABC, abstractmethod
from typing import Optional

from loguru import logger


# ═══════════════════════════════════════════════════════════════
# Top-level convenience API
# ═══════════════════════════════════════════════════════════════

def generate(prompt: str, system_prompt: str = "", **kwargs) -> str:
    """Single-call LLM generate with auto backend selection.

    Args:
        prompt: The user prompt / query text.
        system_prompt: Optional system-level instruction.
        **kwargs: Passed through to client.chat() (temperature, max_tokens, etc.)

    Returns:
        Generated text string. Falls back to mock output if no backend available.
    """
    client = get_llm_client()
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})
    return client.chat(messages, **kwargs)


# ═══════════════════════════════════════════════════════════════
# Abstract base
# ═══════════════════════════════════════════════════════════════

class LLMClient(ABC):
    """Abstract base for LLM backends."""

    @abstractmethod
    def chat(self, messages: list[dict], **kwargs) -> str:
        """Send chat messages, return text response."""
        ...

    @abstractmethod
    def is_available(self) -> bool:
        """Check whether this backend is reachable."""
        ...


# ═══════════════════════════════════════════════════════════════
# Backend implementations
# ═══════════════════════════════════════════════════════════════

class OllamaClient(LLMClient):
    """Ollama local LLM client."""

    def __init__(self, base_url: str = "http://localhost:11434", model: str = "qwen2.5:7b"):
        self.base_url = base_url.rstrip("/")
        self.model = model

    def chat(self, messages: list[dict], temperature: float = 0.7, max_tokens: int = 2048) -> str:
        from ollama import chat as ollama_chat
        response = ollama_chat(
            model=self.model,
            messages=messages,
            options={"temperature": temperature, "num_predict": max_tokens},
        )
        return response["message"]["content"]

    def is_available(self) -> bool:
        try:
            from ollama import list as ollama_list
            models = ollama_list()
            base = self.model.split(":")[0]
            return any(m["model"].startswith(base) for m in models)
        except Exception:
            return False


class OpenAIClient(LLMClient):
    """OpenAI-compatible API client (works with any compatible endpoint)."""

    def __init__(self, api_key: str, base_url: str = "https://api.openai.com/v1", model: str = "gpt-4o"):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model

    def chat(self, messages: list[dict], temperature: float = 0.7, max_tokens: int = 2048) -> str:
        from openai import OpenAI
        client = OpenAI(api_key=self.api_key, base_url=self.base_url)
        response = client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return response.choices[0].message.content

    def is_available(self) -> bool:
        return bool(self.api_key)


class DeepSeekClient(OpenAIClient):
    """DeepSeek API client (OpenAI-compatible endpoint)."""

    def __init__(self, api_key: str, model: str = "deepseek-chat"):
        super().__init__(api_key=api_key, base_url="https://api.deepseek.com", model=model)


class MockOnlyClient(LLMClient):
    """Pure mock client — used when no real LLM backend is available."""

    def chat(self, messages, **kwargs):
        return FallbackLLMClient._mock_chat(messages)

    def is_available(self):
        return True


# ═══════════════════════════════════════════════════════════════
# Fallback chain
# ═══════════════════════════════════════════════════════════════

class FallbackLLMClient(LLMClient):
    """LLM client with automatic fallback: Ollama → DeepSeek → OpenAI → Mock."""

    def __init__(self, clients: list[LLMClient]):
        self.clients = clients

    def chat(self, messages: list[dict], **kwargs) -> str:
        for client in self.clients:
            try:
                if client.is_available():
                    logger.info(f"使用 LLM 后端: {client.__class__.__name__}")
                    return client.chat(messages, **kwargs)
            except Exception as e:
                logger.warning(f"{client.__class__.__name__} 调用失败: {e}")
                continue

        logger.warning("所有 LLM 后端不可用，使用 Mock 模式生成")
        return self._mock_chat(messages)

    def is_available(self) -> bool:
        return any(c.is_available() for c in self.clients)

    @staticmethod
    def _mock_chat(messages: list[dict]) -> str:
        """Mock response when all backends are unavailable."""
        last_msg = messages[-1]["content"] if messages else ""

        if "改写" in last_msg or "重写" in last_msg:
            return (
                "【AI改写版】\n"
                "你知道吗？90%的人都在犯这个错误！\n"
                "每次做这件事的时候，你是不是也感到特别烦恼？\n"
                "其实只需要一个简单的方法，就能彻底解决这个问题。\n"
                "我已经用了3个月，效果真的太明显了！\n"
                "赶紧点赞收藏，评论区告诉我你的想法！"
            )
        elif "分镜" in last_msg or "镜头" in last_msg or "allocate" in last_msg.lower():
            return json.dumps({
                "title": "高效工作法揭秘（AI生成）",
                "shots": [
                    {
                        "shot_id": 1, "duration_sec": 5.0,
                        "scene_description": "主持人面对镜头，科技感背景",
                        "script_text": "你知道吗？90%的人都在浪费工作时间",
                        "subtitle_text": "90%的人都在浪费工作时间",
                        "shot_type": "close_up", "transition": "cut",
                    },
                    {
                        "shot_id": 2, "duration_sec": 6.0,
                        "scene_description": "产品特写展示，慢动作旋转",
                        "script_text": "这个方法让我效率提升了3倍",
                        "subtitle_text": "效率提升3倍！",
                        "shot_type": "product_show", "transition": "dissolve",
                    },
                ],
            }, ensure_ascii=False)
        else:
            return "好的，我已理解你的需求。请提供更多细节以便我给出更好的建议。"


# ═══════════════════════════════════════════════════════════════
# Factory
# ═══════════════════════════════════════════════════════════════

def get_llm_client(config=None) -> LLMClient:
    """Build an LLM client from config, auto-detecting available backends.

    Priority: Ollama (local) → DeepSeek (cloud) → OpenAI (cloud) → Mock

    Args:
        config: OmegaConf config dict. If None, loaded from src.config.get_config().

    Returns:
        A ready-to-use FallbackLLMClient.
    """
    if config is None:
        from src.config import get_config
        config = get_config()

    llm_cfg = config.analyzer.llm
    clients: list[LLMClient] = []

    # 1. Ollama (local, free — preferred)
    ollama_cfg = llm_cfg.ollama
    ollama = OllamaClient(
        base_url=ollama_cfg.get("base_url", "http://localhost:11434"),
        model=ollama_cfg.get("model", "qwen2.5:7b"),
    )
    if ollama.is_available():
        logger.info("LLM 后端: Ollama (本地)")
        clients.append(ollama)
    else:
        logger.info("Ollama 不可用（未启动或模型未安装），将尝试云端 API")

    # 2. DeepSeek API (cheap, Chinese-optimized)
    # 优先读取环境变量 DEEPSEEK_API_KEY，其次读取 config.yaml
    ds_cfg = llm_cfg.get("deepseek", {})
    ds_api_key = os.environ.get("DEEPSEEK_API_KEY", "") or ds_cfg.get("api_key", "")
    if ds_api_key:
        clients.append(DeepSeekClient(
            api_key=ds_api_key,
            model=ds_cfg.get("model", "deepseek-chat"),
        ))
        logger.info("LLM 后端: DeepSeek API (备选)")

    # 3. OpenAI-compatible API
    oai_cfg = llm_cfg.get("openai", {})
    oai_key = oai_cfg.get("api_key", "")
    if oai_key:
        clients.append(OpenAIClient(
            api_key=oai_key,
            base_url=oai_cfg.get("base_url", "https://api.openai.com/v1"),
            model=oai_cfg.get("model", "gpt-4o"),
        ))
        logger.info("LLM 后端: OpenAI API (备选)")

    if not clients:
        logger.warning("没有可用的 LLM 后端，将使用 Mock 模式（同义词替换模拟改写）")
        clients.append(MockOnlyClient())

    return FallbackLLMClient(clients)
