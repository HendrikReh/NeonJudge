"""Private, local model view for direct Gemma 4 chat training."""

import json
from pathlib import Path


def direct_template(source: str) -> str:
    """Match the stock enable_thinking=False generation prefix at the assistant turn."""
    marker = "{%- set thinking_text = message.get('reasoning') or message.get('reasoning_content') -%}"
    flag = "enable_thinking | default(false)"
    if source.count(marker) != 1 or source.count(flag) != 1:
        raise ValueError("Unsupported Gemma 4 chat template")
    empty_channel = r"""{%- if role == 'model' and not enable_thinking and not (message.get('reasoning') or message.get('reasoning_content') or message.get('tool_calls')) -%}
        {{- '<|channel>thought\n<channel|>' -}}
    {%- endif -%}
    """
    return source.replace(marker, empty_channel + marker).replace(flag, "false")


def direct_model(model: Path, destination: Path) -> Path:
    """Both MLX-LM load() and the preflight read the same isolated chat_template.jinja."""
    model = model.resolve(strict=True)
    if json.loads((model / "config.json").read_text())["model_type"] != "gemma4":
        raise ValueError("Expected a Gemma 4 model")
    template = direct_template((model / "chat_template.jinja").read_text())
    weights = list(model.glob("*.safetensors"))
    if not weights or not (model / "tokenizer.json").is_file():
        raise ValueError("Missing local model weights or tokenizer")
    if destination.is_symlink() or destination.resolve() == model:
        raise ValueError("Use a separate local model directory")
    destination.mkdir(parents=True, exist_ok=True)
    files = [*weights, *model.glob("*.json")]
    target = destination / "chat_template.jinja"
    expected = {p.name for p in files} | {target.name}
    if any(p.name not in expected for p in destination.iterdir()):
        raise ValueError("Unexpected files in model view")
    for p in files:
        link = destination / p.name
        if link.is_symlink() and link.resolve(strict=True) == p.resolve(strict=True):
            continue
        link.symlink_to(p)
    if target.is_symlink() or (target.exists() and target.read_text() != template):
        raise ValueError("Conflicting local chat template")
    if not target.exists():
        with target.open("x") as f:
            f.write(template)
    return destination.resolve()
