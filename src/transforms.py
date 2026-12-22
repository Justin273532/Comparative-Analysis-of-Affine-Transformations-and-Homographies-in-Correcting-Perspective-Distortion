import numpy as np


def _points(points):
    p = np.asarray(points, dtype=float)
    if p.ndim != 2 or p.shape[1] != 2 or not np.isfinite(p).all():
        raise ValueError("Titik harus berupa array N x 2 dengan nilai hingga.")
    return p


def _pair(src, dst, minimum):
    src, dst = _points(src), _points(dst)
    if src.shape != dst.shape or len(src) < minimum:
        raise ValueError(f"Diperlukan minimal {minimum} pasang korespondensi.")
    return src, dst


def normalize_points(points):
    p = _points(points)
    center = p.mean(axis=0)
    distance = np.linalg.norm(p - center, axis=1).mean()
    if distance <= np.finfo(float).eps:
        raise ValueError("Konfigurasi titik degeneratif.")
    s = np.sqrt(2) / distance
    T = np.array([[s, 0, -s*center[0]], [0, s, -s*center[1]], [0, 0, 1]])
    return project_points(T, p), T


def project_points(H, points):
    p = _points(points)
    H = np.asarray(H, dtype=float)
    if H.shape != (3, 3) or not np.isfinite(H).all():
        raise ValueError("Matriks transformasi harus berukuran 3 x 3 dan hingga.")
    q = np.column_stack((p, np.ones(len(p)))) @ H.T
    scale = np.linalg.norm(H[2, :]) * np.linalg.norm(
        np.column_stack((p, np.ones(len(p)))), axis=1
    )
    if np.any(np.abs(q[:, 2]) <= 1e-12 * scale):
        raise ValueError("Titik hasil berada di atau terlalu dekat tak hingga.")
    return q[:, :2] / q[:, 2, None]


def estimate_affine(src, dst):
    src, dst = _pair(src, dst, 3)
    p, Ts = normalize_points(src)
    q, Td = normalize_points(dst)
    A = np.zeros((2 * len(p), 6))
    A[0::2, :3] = np.column_stack((p, np.ones(len(p))))
    A[1::2, 3:] = np.column_stack((p, np.ones(len(p))))
    params, _, rank, _ = np.linalg.lstsq(A, q.ravel(), rcond=None)
    if rank < 6:
        raise ValueError("Titik sumber tidak cukup independen untuk afin.")
    Hn = np.vstack((params.reshape(2, 3), [0, 0, 1]))
    H = np.linalg.solve(Td, Hn @ Ts)
    H /= H[2, 2]
    if np.linalg.matrix_rank(H) < 3:
        raise ValueError("Hasil transformasi afin singular.")
    return H


def estimate_homography(src, dst):
    src, dst = _pair(src, dst, 4)
    p, Ts = normalize_points(src)
    q, Td = normalize_points(dst)
    n = len(p)
    A = np.zeros((2 * n, 9))
    xy1 = np.column_stack((p, np.ones(n)))
    A[0::2, :3] = xy1
    A[0::2, 6:] = -q[:, 0, None] * xy1
    A[1::2, 3:6] = xy1
    A[1::2, 6:] = -q[:, 1, None] * xy1
    _, s, Vt = np.linalg.svd(A, full_matrices=(A.shape[0] < A.shape[1]))
    tol = s[0] * max(A.shape) * np.finfo(float).eps
    if np.count_nonzero(s > tol) < 8:
        raise ValueError("Korespondensi homografi degeneratif.")
    Hn = Vt[-1].reshape(3, 3)
    H = np.linalg.solve(Td, Hn @ Ts)
    norm = np.linalg.norm(H)
    if norm == 0 or np.linalg.matrix_rank(H) < 3:
        raise ValueError("Homografi singular.")
    H /= H[2, 2] if abs(H[2, 2]) > 1e-12 * norm else norm
    return H


def corners(width, height):
    if width < 2 or height < 2:
        raise ValueError("Ukuran citra harus minimal 2 x 2.")
    return np.array([[0, 0], [width-1, 0], [width-1, height-1],
                     [0, height-1]], float)
