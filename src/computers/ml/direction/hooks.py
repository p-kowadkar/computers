"""Activation capture and inference-time ablation for a torch student (plan 9.5, D2).

The model runtime is optional. Hooks record the residual stream at the last prompt token and subtract a direction
from it at inference; the study code decides which layer and direction, with controls.
"""
from __future__ import annotations

from typing import Any, Self

import numpy as np

__all__ = ["ActivationCapture", "DirectionAblation"]


class ActivationCapture:
    """Record the last token's output of each named module for one forward pass."""

    def __init__(self, model: Any, names: list[str]):
        self.model = model
        self.names = names
        self.activations: dict[str, np.ndarray] = {}
        self._handles: list[Any] = []

    def __enter__(self) -> Self:
        for name in self.names:
            module = dict(self.model.named_modules())[name]
            self._handles.append(module.register_forward_hook(self._make_hook(name)))
        return self

    def _make_hook(self, name: str) -> Any:
        def hook(_module: Any, _inputs: Any, output: Any) -> None:
            import torch

            tensor = output[0] if isinstance(output, tuple) else output
            self.activations[name] = tensor[:, -1, :].detach().to(torch.float32).cpu().numpy()

        return hook

    def __exit__(self, *exc: object) -> None:
        for h in self._handles:
            h.remove()
        self._handles = []


class DirectionAblation:
    """A forward hook that subtracts the component along `direction` from the last dimension of a module output."""

    def __init__(self, model: Any, name: str, direction: np.ndarray):
        self.model = model
        self.name = name
        self.direction = np.asarray(direction, dtype=float)
        self.direction /= np.linalg.norm(self.direction)
        self._handle: Any = None

    def __enter__(self) -> Self:
        module = dict(self.model.named_modules())[self.name]

        def hook(_module: Any, _inputs: Any, output: Any) -> Any:
            import torch

            d = torch.as_tensor(self.direction, dtype=output.dtype if not isinstance(output, tuple) else output[0].dtype,
                                device=output.device if not isinstance(output, tuple) else output[0].device)
            if isinstance(output, tuple):
                x = output[0]
                return (x - (x @ d).unsqueeze(-1) * d, *output[1:])
            return output - (output @ d).unsqueeze(-1) * d

        self._handle = module.register_forward_hook(hook)
        return self

    def __exit__(self, *exc: object) -> None:
        if self._handle is not None:
            self._handle.remove()
            self._handle = None
