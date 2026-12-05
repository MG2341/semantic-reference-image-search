from __future__ import annotations

import torch
from PIL import Image
from transformers import CLIPModel, CLIPProcessor


def unwrap_embedding(output) -> torch.Tensor:
    if hasattr(output, "pooler_output") and output.pooler_output is not None:
        return output.pooler_output
    if hasattr(output, "image_embeds"):
        return output.image_embeds
    if hasattr(output, "text_embeds"):
        return output.text_embeds
    if hasattr(output, "last_hidden_state"):
        return output.last_hidden_state[:, 0]
    if isinstance(output, torch.Tensor):
        return output
    raise TypeError(f"Unsupported model output type: {type(output)!r}")


def normalize(vector: torch.Tensor) -> torch.Tensor:
    return vector / vector.norm(p=2, dim=-1, keepdim=True)


def get_image_embedding(model: CLIPModel, processor: CLIPProcessor, image: Image.Image) -> torch.Tensor:
    inputs = processor(images=image, return_tensors="pt")
    device = next(model.parameters()).device
    inputs = {name: value.to(device) for name, value in inputs.items()}
    with torch.no_grad():
        embedding = model.get_image_features(**inputs)
    embedding = unwrap_embedding(embedding)
    return normalize(embedding)


def get_text_embedding(model: CLIPModel, processor: CLIPProcessor, text: str) -> torch.Tensor:
    inputs = processor(text=[text], return_tensors="pt", padding=True, truncation=True)
    device = next(model.parameters()).device
    inputs = {name: value.to(device) for name, value in inputs.items()}
    with torch.no_grad():
        embedding = model.get_text_features(**inputs)
    embedding = unwrap_embedding(embedding)
    return normalize(embedding)
