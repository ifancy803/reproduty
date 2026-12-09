"""Deterministic multi-metric time-series forecasting reproduction."""

from __future__ import annotations

import math

SEED = 2026
TRAIN_SIZE = 240
TEST_SIZE = 60
PHI = 0.82


def noise(index: int) -> float:
    """Small deterministic pseudo-random component without external state."""
    raw = math.sin(index * 12.9898 + SEED * 0.001) * 43758.5453
    return (raw - math.floor(raw) - 0.5) * 0.08


def generate_series() -> list[float]:
    values = [0.0]
    for index in range(1, TRAIN_SIZE + TEST_SIZE + 1):
        seasonal = 0.18 * math.sin(2 * math.pi * index / 12)
        values.append(PHI * values[-1] + seasonal + noise(index))
    return values


def solve_normal_equations(rows: list[list[float]], targets: list[float]) -> list[float]:
    width = len(rows[0])
    matrix = [[sum(row[i] * row[j] for row in rows) for j in range(width)] for i in range(width)]
    vector = [sum(row[i] * target for row, target in zip(rows, targets)) for i in range(width)]

    for column in range(width):
        pivot = max(range(column, width), key=lambda row: abs(matrix[row][column]))
        matrix[column], matrix[pivot] = matrix[pivot], matrix[column]
        vector[column], vector[pivot] = vector[pivot], vector[column]
        divisor = matrix[column][column]
        if abs(divisor) < 1e-12:
            raise RuntimeError("singular regression matrix")
        for item in range(column, width):
            matrix[column][item] /= divisor
        vector[column] /= divisor
        for row in range(width):
            if row == column:
                continue
            factor = matrix[row][column]
            for item in range(column, width):
                matrix[row][item] -= factor * matrix[column][item]
            vector[row] -= factor * vector[column]
    return vector


def features(previous: float, index: int) -> list[float]:
    return [
        previous,
        math.sin(2 * math.pi * index / 12),
        math.cos(2 * math.pi * index / 12),
        1.0,
    ]


def main() -> None:
    series = generate_series()
    train_rows = [features(series[index - 1], index) for index in range(1, TRAIN_SIZE + 1)]
    train_targets = [series[index] for index in range(1, TRAIN_SIZE + 1)]
    weights = solve_normal_equations(train_rows, train_targets)

    errors: list[float] = []
    for index in range(TRAIN_SIZE + 1, TRAIN_SIZE + TEST_SIZE + 1):
        prediction = sum(
            weight * value
            for weight, value in zip(weights, features(series[index - 1], index))
        )
        errors.append(prediction - series[index])

    mae = sum(abs(error) for error in errors) / len(errors)
    rmse = math.sqrt(sum(error * error for error in errors) / len(errors))
    print(f"domain=time-series model=seasonal-ar seed={SEED}")
    print(f"train_samples={TRAIN_SIZE} test_samples={TEST_SIZE}")
    print(f"mae={mae:.6f}")
    print(f"rmse={rmse:.6f}")


if __name__ == "__main__":
    main()
