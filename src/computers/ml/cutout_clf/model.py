"""Classifier A's model (spec S12 R3): a pretrained encoder, the series kind as a side input, a linear head.

`make_encoder("convnext_tiny")` is torchvision's ConvNeXt-Tiny with ImageNet weights; `make_encoder("tiny")` is a small
random network for tests, so no test downloads weights. Training follows the plan: a probe on frozen features first,
then the last stage unfrozen at a lower learning rate. Temperature scaling calibrates the output.
"""
from __future__ import annotations

import math
from collections.abc import Callable

import numpy as np
import torch
from torch import Tensor, nn

__all__ = ["ClassifierA", "augment", "fit_temperature", "make_encoder", "to_input"]

IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)
N_KINDS = 4
SIZE = 128


def to_input(images: np.ndarray | Tensor) -> Tensor:
    """(n, 64, 64) scaled crops to (n, 3, 128, 128), ImageNet-normalised."""
    x = torch.as_tensor(images, dtype=torch.float32)
    x = nn.functional.interpolate(x[:, None], size=(SIZE, SIZE), mode="bilinear", align_corners=False).repeat(1, 3, 1, 1)
    mean = torch.tensor(IMAGENET_MEAN, device=x.device).view(1, 3, 1, 1)
    std = torch.tensor(IMAGENET_STD, device=x.device).view(1, 3, 1, 1)
    return (x - mean) / std


def augment(images: Tensor, gen: torch.Generator) -> Tensor:
    """Rotations by 90 degrees, flips and mild Gaussian noise, on (n, 64, 64) scaled crops. Valid for star images."""
    out = []
    k = torch.randint(0, 4, (images.shape[0],), generator=gen)
    flip = torch.rand(images.shape[0], generator=gen) < 0.5
    for i in range(images.shape[0]):
        x = torch.rot90(images[i], int(k[i]), (0, 1))
        out.append(torch.flip(x, (1,)) if flip[i] else x)
    x = torch.stack(out)
    return x + 0.01 * torch.randn(x.shape, generator=gen)


def make_encoder(name: str = "convnext_tiny", *, pretrained: bool = True) -> tuple[nn.Module, int, Callable[[nn.Module], list[nn.Parameter]]]:
    """(encoder that maps (n, 3, 128, 128) to (n, d), d, a function that returns the last stage's parameters).

    `pretrained=False` builds the architecture only, for loading a checkpoint that already holds every weight.
    """
    if name == "tiny":
        enc = nn.Sequential(nn.Conv2d(3, 8, 3, stride=2, padding=1), nn.ReLU(), nn.Conv2d(8, 16, 3, stride=2, padding=1), nn.ReLU(),
                            nn.AdaptiveAvgPool2d(1), nn.Flatten())  # fmt: skip
        return enc, 16, lambda m: list(m[2].parameters())
    if name == "convnext_tiny":
        from torchvision.models import ConvNeXt_Tiny_Weights, convnext_tiny

        weights = ConvNeXt_Tiny_Weights.IMAGENET1K_V1 if pretrained else None
        net = convnext_tiny(weights=weights)
        enc = nn.Sequential(net.features, net.avgpool, net.classifier[0], nn.Flatten())  # torchvision's order: pool, LayerNorm2d, flatten
        return enc, 768, lambda m: list(m[0][-1].parameters())
    raise ValueError(f"unknown encoder {name!r}")


class ClassifierA(nn.Module):
    def __init__(self, encoder: nn.Module, dim: int) -> None:
        super().__init__()
        self.encoder = encoder
        self.kind = nn.Embedding(N_KINDS, 8)
        self.head = nn.Linear(dim + 8, 1)
        self.temperature = nn.Parameter(torch.ones(1), requires_grad=False)

    def features(self, x: Tensor) -> Tensor:
        return self.encoder(x)

    def logits(self, x: Tensor, kind: Tensor) -> Tensor:
        return self.head(torch.cat([self.features(x), self.kind(kind)], dim=1)).squeeze(1)

    def forward(self, x: Tensor, kind: Tensor) -> Tensor:
        """Calibrated P(real star)."""
        return torch.sigmoid(self.logits(x, kind) / self.temperature)


def fit_temperature(logits: np.ndarray, y: np.ndarray) -> float:
    """The temperature that minimises the negative log-likelihood of `y` under sigmoid(logits / T), by a log-spaced search."""
    z = np.asarray(logits, dtype=float)
    y = np.asarray(y, dtype=float)

    def nll(t: float) -> float:
        p = 1.0 / (1.0 + np.exp(-z / t))
        p = np.clip(p, 1e-7, 1 - 1e-7)
        return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))

    grid = np.exp(np.linspace(math.log(0.05), math.log(20.0), 400))
    return float(grid[int(np.argmin([nll(t) for t in grid]))])
