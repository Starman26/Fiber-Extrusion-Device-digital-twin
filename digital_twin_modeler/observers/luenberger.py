"""Luenberger observer of a linear system, gain by pole placement.

    x' = A x + B u,  y = C x                      real system, only y is measured
    x_hat' = A x_hat + B u + L (y - C x_hat)      observer; the error decays with eig(A - L C)
"""
import numpy as np

__all__ = ["LuenbergerObserver", "acker", "is_observable", "observability_matrix"]


def observability_matrix(A, C) -> np.ndarray:
    A, C = np.atleast_2d(np.asarray(A, float)), np.atleast_2d(np.asarray(C, float))
    rows, block = [], C
    for _ in range(A.shape[0]):
        rows.append(block)
        block = block @ A
    return np.vstack(rows)


def is_observable(A, C) -> bool:
    return int(np.linalg.matrix_rank(observability_matrix(A, C))) == np.atleast_2d(A).shape[0]


def acker(A, C, poles) -> np.ndarray:
    """Gain L (n x 1) with eig(A - L C) = poles. Single output (Ackermann's formula on the dual system)."""
    A, C = np.atleast_2d(np.asarray(A, float)), np.atleast_2d(np.asarray(C, float))
    n = A.shape[0]
    if C.shape != (1, n):
        raise ValueError(f"C must be 1 x {n} (single output), got {C.shape}")
    if len(poles) != n:
        raise ValueError(f"{n} poles expected, got {len(poles)}")
    O = observability_matrix(A, C)
    if int(np.linalg.matrix_rank(O)) < n:
        raise ValueError("system is not observable")
    coefficients = np.real(np.poly(poles))
    p_A = sum(c * np.linalg.matrix_power(A, n - i) for i, c in enumerate(coefficients))
    last = np.zeros((n, 1))
    last[-1, 0] = 1.0
    return p_A @ np.linalg.solve(O, last)


class LuenbergerObserver:
    """State observer of x' = A x + B u, y = C x (one output).

    poles: observer poles [1/s], usually 5-12 times faster than the slowest pole of A.
    step(u, y, dt): Euler step with the measurement y; returns x_hat. innovation = y - C x_hat before the step.
    """

    def __init__(self, A, B, C, poles, x0=None):
        self.A = np.atleast_2d(np.asarray(A, float))
        n = self.A.shape[0]
        self.B = np.asarray(B, float).reshape(n, -1)
        self.C = np.atleast_2d(np.asarray(C, float))
        self.poles = tuple(poles)
        self.L = acker(self.A, self.C, self.poles)
        self.x_hat = np.zeros(n) if x0 is None else np.asarray(x0, float).reshape(n).copy()
        self.innovation = float("nan")

    @property
    def error_poles(self) -> np.ndarray:
        return np.linalg.eigvals(self.A - self.L @ self.C)

    def step(self, u, y: float, dt: float) -> np.ndarray:
        u = np.atleast_1d(np.asarray(u, float))
        self.innovation = float(y - (self.C @ self.x_hat)[0])
        self.x_hat = self.x_hat + dt * (self.A @ self.x_hat + self.B @ u + self.L[:, 0] * self.innovation)
        return self.x_hat
