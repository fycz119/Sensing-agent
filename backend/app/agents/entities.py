"""Entity extraction + alias resolution (PART 6.2).

Deterministic gazetteer + pattern extraction; LLM enrichment when configured.
Aliases are resolved to a single canonical entity to avoid duplicates.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.event import Entity

# canonical name -> (type, aliases)
GAZETTEER: dict[str, tuple[str, list[str]]] = {
    "OpenAI": ("company", ["open ai", "openai"]),
    "Anthropic": ("company", ["anthropic"]),
    "Google DeepMind": ("company", ["deepmind", "google deepmind"]),
    "Google": ("company", ["google", "alphabet"]),
    "Meta": ("company", ["meta", "meta ai", "facebook"]),
    "Microsoft": ("company", ["microsoft", "msft"]),
    "NVIDIA": ("company", ["nvidia", "nvidia corp"]),
    "AMD": ("company", ["amd", "advanced micro devices"]),
    "Intel": ("company", ["intel"]),
    "TSMC": ("company", ["tsmc", "taiwan semiconductor"]),
    "Hugging Face": ("company", ["hugging face", "huggingface", "hf"]),
    "Mistral AI": ("company", ["mistral", "mistral ai"]),
    "DeepSeek": ("company", ["deepseek", "deep seek"]),
    "Alibaba": ("company", ["alibaba", "aliyun", "alibaba cloud"]),
    "ByteDance": ("company", ["bytedance", "byte dance"]),
    "xAI": ("company", ["xai", "x.ai"]),
    "Apple": ("company", ["apple"]),
    "Amazon": ("company", ["amazon", "aws", "amazon web services"]),
    "Cloudflare": ("company", ["cloudflare"]),
    "Databricks": ("company", ["databricks"]),
    "Scale AI": ("company", ["scale ai", "scaleai"]),
    "Perplexity": ("company", ["perplexity", "perplexity ai"]),
    "Cursor": ("product", ["cursor"]),
    "GitHub": ("product", ["github"]),
    "GPT-4o": ("model", ["gpt-4o", "gpt4o"]),
    "GPT-5": ("model", ["gpt-5", "gpt5"]),
    "Claude": ("model", ["claude", "claude 3", "claude 4"]),
    "Gemini": ("model", ["gemini"]),
    "Llama": ("model", ["llama", "llama 3", "llama 4"]),
    "Qwen": ("model", ["qwen", "qwen2", "qwen3"]),
    "Mistral": ("model", ["mistral 7b", "mixtral"]),
    "Stable Diffusion": ("model", ["stable diffusion", "sdxl"]),
    "PyTorch": ("framework", ["pytorch", "torch"]),
    "TensorFlow": ("framework", ["tensorflow"]),
    "JAX": ("framework", ["jax"]),
    "vLLM": ("framework", ["vllm"]),
    "llama.cpp": ("framework", ["llama.cpp", "llamacpp"]),
    "TensorRT": ("framework", ["tensorrt", "tensorrt-llm"]),
    "LangChain": ("framework", ["langchain"]),
    "LangGraph": ("framework", ["langgraph"]),
    "Kubernetes": ("framework", ["kubernetes", "k8s"]),
    "PostgreSQL": ("technology", ["postgresql", "postgres"]),
    "Redis": ("technology", ["redis"]),
    "CUDA": ("technology", ["cuda"]),
    "RISC-V": ("technology", ["risc-v", "riscv"]),
    "HBM": ("technology", ["hbm", "hbm3", "hbm4"]),
    "Transformer": ("technology", ["transformer", "transformers"]),
    "Mixture of Experts": ("technology", ["mixture of experts", "moe"]),
    "Speculative Decoding": ("technology", ["speculative decoding"]),
    "Quantization": ("technology", ["quantization"]),
    "RLHF": ("technology", ["rlhf"]),
    "Sequoia Capital": ("investor", ["sequoia", "sequoia capital"]),
    "Andreessen Horowitz": ("investor", ["andreessen horowitz", "a16z"]),
    "Y Combinator": ("investor", ["y combinator", "ycombinator", "yc"]),
    "Lightspeed": ("investor", ["lightspeed", "lightspeed venture partners"]),
    "MIT": ("institution", ["mit", "massachusetts institute of technology"]),
    "Stanford": ("institution", ["stanford", "stanford university"]),
    "Berkeley": ("institution", ["berkeley", "uc berkeley"]),
    "Tsinghua University": ("institution", ["tsinghua", "tsinghua university"]),
    "Carnegie Mellon": ("institution", ["carnegie mellon", "cmu"]),
}

_ALIAS_LOOKUP: dict[str, str] = {}
for _canonical, (_type, _aliases) in GAZETTEER.items():
    for _alias in _aliases + [_canonical]:
        _ALIAS_LOOKUP[_alias.lower()] = _canonical

_REPO_RE = re.compile(r"\b([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)\b")
_FUNDING_RE = re.compile(r"\b(series [a-f]|seed round|pre-seed)\b", re.I)


def normalize_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())


@dataclass
class ExtractedEntity:
    name: str
    entity_type: str
    surface: str


def extract_entities(title: str, summary: str, content_kind: str = "article") -> list[ExtractedEntity]:
    text = f"{title}\n{summary}"
    lower = text.lower()
    found: dict[str, ExtractedEntity] = {}
    for alias, canonical in _ALIAS_LOOKUP.items():
        pattern = r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])"
        if re.search(pattern, lower):
            etype = GAZETTEER[canonical][0]
            found[canonical] = ExtractedEntity(canonical, etype, alias)
    if content_kind == "repo":
        m = _REPO_RE.search(title)
        if m and "/" in m.group(1) and not m.group(1).startswith("http"):
            found[m.group(1)] = ExtractedEntity(m.group(1), "repository", m.group(1))
    for m in _FUNDING_RE.finditer(text):
        name = m.group(1).title()
        found[name] = ExtractedEntity(name, "funding_round", m.group(1))
    return list(found.values())


def resolve_entity(db: Session, extracted: ExtractedEntity) -> Entity:
    """Resolve aliases to one canonical entity; create only when genuinely new."""
    norm = normalize_name(extracted.name)
    entity = db.execute(select(Entity).where(Entity.normalized_name == norm)).scalar_one_or_none()
    if entity is None:
        # check aliases of existing entities
        for candidate in db.execute(select(Entity).where(Entity.entity_type == extracted.entity_type)).scalars():
            if norm in {normalize_name(a) for a in candidate.aliases}:
                entity = candidate
                break
    if entity is None:
        entity = Entity(canonical_name=extracted.name, normalized_name=norm,
                        entity_type=extracted.entity_type, aliases=[extracted.surface],
                        mention_count=0)
        db.add(entity)
        db.flush()
    else:
        if extracted.surface not in entity.aliases and extracted.surface.lower() != entity.canonical_name.lower():
            entity.aliases = entity.aliases + [extracted.surface]
    entity.mention_count += 1
    return entity