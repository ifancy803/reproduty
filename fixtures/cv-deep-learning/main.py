"""Small deterministic computer-vision deep-learning reproduction.

The task classifies synthetic 16x16 grayscale images containing horizontal,
vertical, or diagonal strokes. It uses a convolutional neural network with
NumPy so the demo stays lightweight and runs without a GPU or a large deep
learning framework.
"""

from __future__ import annotations

import time

import numpy as np


SEED = 2026
IMAGE_SIZE = 16
NUM_CLASSES = 3
rng = np.random.default_rng(SEED)


def make_dataset(size: int) -> tuple[np.ndarray, np.ndarray]:
    labels = np.tile(np.arange(NUM_CLASSES), size // NUM_CLASSES + 1)[:size]
    images = np.zeros((size, 1, IMAGE_SIZE, IMAGE_SIZE), dtype=np.float32)
    for index, label in enumerate(labels):
        row = int(rng.integers(4, 11))
        col = int(rng.integers(4, 11))
        if label == 0:  # horizontal
            images[index, 0, row : row + 2, 2:14] = 1.0
        elif label == 1:  # vertical
            images[index, 0, 2:14, col : col + 2] = 1.0
        else:  # diagonal
            for offset in range(10):
                rr = 3 + offset
                cc = min(IMAGE_SIZE - 1, 3 + offset)
                images[index, 0, rr, cc] = 1.0
                if cc + 1 < IMAGE_SIZE:
                    images[index, 0, rr, cc + 1] = 1.0
        images[index] += rng.normal(0, 0.08, images[index].shape)
    return np.clip(images, 0, 1), labels.astype(np.int64)


def im2col(images: np.ndarray) -> np.ndarray:
    padded = np.pad(images, ((0, 0), (0, 0), (1, 1), (1, 1)))
    return np.lib.stride_tricks.sliding_window_view(padded, (3, 3), axis=(2, 3))


def conv_forward(images: np.ndarray, kernel: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    windows = im2col(images)[:, 0]
    conv = np.einsum("nxyij,oij->noxy", windows, kernel, optimize=True)
    return conv, windows


def pool_forward(relu: np.ndarray) -> np.ndarray:
    batch, channels, height, width = relu.shape
    blocks = relu.reshape(batch, channels, height // 2, 2, width // 2, 2)
    return blocks.mean(axis=(3, 5))


def softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - logits.max(axis=1, keepdims=True)
    exp = np.exp(shifted)
    return exp / exp.sum(axis=1, keepdims=True)


def accuracy(images: np.ndarray, labels: np.ndarray, weights: dict[str, np.ndarray]) -> float:
    conv, _ = conv_forward(images, weights["kernel"])
    pooled = pool_forward(np.maximum(conv, 0))
    hidden = np.tanh(pooled.reshape(len(images), -1) @ weights["w1"] + weights["b1"])
    logits = hidden @ weights["w2"] + weights["b2"]
    predictions = logits.argmax(axis=1)
    return float((predictions == labels).mean())


def main() -> None:
    started = time.perf_counter()
    print(f"dataset=synthetic-strokes seed={SEED}")
    train_x, train_y = make_dataset(240)
    test_x, test_y = make_dataset(90)

    weights = {
        "kernel": rng.normal(0, np.sqrt(2 / 9), (8, 3, 3)).astype(np.float32),
        "w1": rng.normal(0, np.sqrt(2 / 512), (512, 32)).astype(np.float32),
        "b1": np.zeros(32, dtype=np.float32),
        "w2": rng.normal(0, np.sqrt(2 / 32), (32, NUM_CLASSES)).astype(np.float32),
        "b2": np.zeros(NUM_CLASSES, dtype=np.float32),
    }

    learning_rate = 0.015
    batch_size = 30
    for epoch in range(12):
        order = rng.permutation(len(train_x))
        for start in range(0, len(train_x), batch_size):
            indices = order[start : start + batch_size]
            images = train_x[indices]
            labels = train_y[indices]
            batch = len(indices)

            conv, windows = conv_forward(images, weights["kernel"])
            relu = np.maximum(conv, 0)
            pooled = pool_forward(relu)
            flat = pooled.reshape(batch, -1)
            hidden = np.tanh(flat @ weights["w1"] + weights["b1"])
            logits = hidden @ weights["w2"] + weights["b2"]
            probabilities = softmax(logits)

            target = np.zeros_like(probabilities)
            target[np.arange(batch), labels] = 1
            grad_logits = (probabilities - target) / batch
            grad_w2 = hidden.T @ grad_logits
            grad_b2 = grad_logits.sum(axis=0)
            grad_hidden = grad_logits @ weights["w2"].T
            grad_pre_hidden = grad_hidden * (1 - hidden**2)
            grad_w1 = flat.T @ grad_pre_hidden
            grad_b1 = grad_pre_hidden.sum(axis=0)
            grad_flat = grad_pre_hidden @ weights["w1"].T
            grad_pool = grad_flat.reshape(batch, 8, 8, 8).transpose(0, 3, 1, 2)
            grad_relu = np.repeat(np.repeat(grad_pool, 2, axis=2), 2, axis=3)
            grad_conv = grad_relu * (conv > 0)
            grad_kernel = np.einsum("noxy,nxyij->oij", grad_conv, windows, optimize=True)

            weights["kernel"] -= learning_rate * grad_kernel
            weights["w1"] -= learning_rate * grad_w1
            weights["b1"] -= learning_rate * grad_b1
            weights["w2"] -= learning_rate * grad_w2
            weights["b2"] -= learning_rate * grad_b2

        if epoch in {0, 3, 7, 11}:
            print(f"epoch={epoch + 1} train_accuracy={accuracy(train_x, train_y, weights):.4f}")

    test_accuracy = accuracy(test_x, test_y, weights)
    elapsed = time.perf_counter() - started
    print("architecture=conv2d(8,3x3)-relu-avgpool(2x2)-dense(32)-dense(3)")
    print(f"accuracy={test_accuracy:.4f}")
    print(f"training_seconds={elapsed:.2f}")
    if test_accuracy < 0.85:
        raise RuntimeError(f"CV deep learning demo did not reach expected accuracy: {test_accuracy}")


if __name__ == "__main__":
    main()
