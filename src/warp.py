import numpy as np


def warp_inverse(image, H, width, height, border=0, chunk_rows=128):
    src = np.asarray(image)
    if src.ndim not in (2, 3) or src.size == 0:
        raise ValueError("Citra harus grayscale atau multikanal.")
    if width <= 0 or height <= 0 or chunk_rows <= 0:
        raise ValueError("Ukuran keluaran dan chunk harus positif.")
    H = np.asarray(H, dtype=float)
    if H.shape != (3, 3) or not np.isfinite(H).all():
        raise ValueError("H harus matriks 3 x 3 hingga.")
    inv = np.linalg.inv(H)
    gray = src.ndim == 2
    src = src[:, :, None] if gray else src
    sh, sw, channels = src.shape
    out = np.full((height, width, channels), border, dtype=np.float64)
    xx = np.arange(width, dtype=float)
    for start in range(0, height, chunk_rows):
        end = min(height, start + chunk_rows)
        X, Y = np.meshgrid(xx, np.arange(start, end, dtype=float))
        dest = np.stack((X.ravel(), Y.ravel(), np.ones(X.size)), axis=0)
        q = inv @ dest
        denom = np.abs(q[2]) > 1e-12 * np.linalg.norm(inv[2]) * np.linalg.norm(dest, axis=0)
        x = np.divide(q[0], q[2], out=np.zeros_like(q[0]), where=denom)
        y = np.divide(q[1], q[2], out=np.zeros_like(q[1]), where=denom)
        eps = 1e-7
        valid = denom & np.isfinite(x) & np.isfinite(y) & (x >= -eps) & (x <= sw-1+eps) & (y >= -eps) & (y <= sh-1+eps)
        x = np.clip(x[valid], 0, sw-1)
        y = np.clip(y[valid], 0, sh-1)
        i, j = np.floor(x).astype(int), np.floor(y).astype(int)
        i1, j1 = np.minimum(i+1, sw-1), np.minimum(j+1, sh-1)
        a, b = (x-i)[:, None], (y-j)[:, None]
        values = ((1-a)*(1-b)*src[j,i] + a*(1-b)*src[j,i1]
                  + (1-a)*b*src[j1,i] + a*b*src[j1,i1])
        out[start:end].reshape(-1, channels)[valid] = values
    if np.issubdtype(src.dtype, np.integer):
        info = np.iinfo(src.dtype)
        out = np.rint(np.clip(out, info.min, info.max)).astype(src.dtype)
    else:
        out = out.astype(src.dtype)
    return out[:, :, 0] if gray else out
