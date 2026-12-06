"""Neighborhood attention (NATTEN semantics) in plain PyTorch -> runs on the Apple GPU (MPS), where NATTEN has no kernels.

Same maths as natten.functional na1d_qk / na1d_av / na2d_qk / na2d_av (non-causal, with dilation and relative
position bias), layout [batch, heads, *spatial, dim]:
  - positions are split in `dilation` groups (i % d); inside a group the window of K neighbours is centred on the
    position and shifted (not padded) at the borders: start = clamp(i//d - K//2, 0, Lg - K);
  - rpb index of a neighbour = (its group index - i//d) + K - 1.
Checked against NATTEN on CPU (test at the bottom). Used by PhraseCraft to run allin1's DiNAT on the GPU.
"""
import torch


def _neighbours(L, K, d, device):
    """-> idx [L, K] absolute neighbour positions, rel [L, K] rpb indices."""
    i = torch.arange(L, device=device)
    g, ii = i % d, i // d
    Lg = (L - g + d - 1) // d                                  # length of each position's dilation group
    start = torch.minimum(torch.clamp(ii - K // 2, min=0), Lg - K)
    n = start[:, None] + torch.arange(K, device=device)[None, :]    # group indices of the neighbours
    return g[:, None] + n * d, n - ii[:, None] + K - 1


def na1d_qk(q, k, kernel_size, dilation, rpb=None):
    B, H, L, D = q.shape
    idx, rel = _neighbours(L, kernel_size, dilation, q.device)
    attn = torch.einsum('bhld,bhlkd->bhlk', q, k[:, :, idx])        # k[:, :, idx]: [B, H, L, K, D]
    if rpb is not None: attn = attn + rpb[:, rel][None]             # rpb [H, 2K-1] -> [1, H, L, K]
    return attn


def na1d_av(attn, v, kernel_size, dilation):
    idx, _ = _neighbours(v.shape[2], kernel_size, dilation, v.device)
    return torch.einsum('bhlk,bhlkd->bhld', attn, v[:, :, idx])


def na2d_qk(q, k, kernel_size, dilation, rpb=None):
    B, H, X, Y, D = q.shape; K = kernel_size
    ix, rx = _neighbours(X, K, dilation, q.device); iy, ry = _neighbours(Y, K, dilation, q.device)
    kn = k[:, :, ix][:, :, :, :, iy]                                  # [B, H, X, Kx, Y, Ky, D]
    attn = torch.einsum('bhxyd,bhxayzd->bhxyaz', q, kn)               # [B, H, X, Y, Kx, Ky]
    if rpb is not None:
        attn = attn + rpb[:, rx[:, None, :, None], ry[None, :, None, :]][None]   # [1, H, X, Y, Kx, Ky]
    return attn.reshape(B, H, X, Y, K * K)


def na2d_av(attn, v, kernel_size, dilation):
    B, H, X, Y, D = v.shape; K = kernel_size
    ix, _ = _neighbours(X, K, dilation, v.device); iy, _ = _neighbours(Y, K, dilation, v.device)
    vn = v[:, :, ix][:, :, :, :, iy]                                  # [B, H, X, Kx, Y, Ky, D]
    return torch.einsum('bhxyaz,bhxayzd->bhxyd', attn.reshape(B, H, X, Y, K, K), vn)


def patch_allin1():
    """make allin1's DiNAT use these functions (call before the model is built)."""
    import allin1.models.dinat as D
    D.natten1dqkrpb = lambda q, k, rpb, ks, dil: na1d_qk(q, k, ks, dil, rpb)
    D.natten2dqkrpb = lambda q, k, rpb, ks, dil: na2d_qk(q, k, ks, dil, rpb)
    D.natten1dav = lambda a, v, ks, dil: na1d_av(a, v, ks, dil)
    D.natten2dav = lambda a, v, ks, dil: na2d_av(a, v, ks, dil)


if __name__ == '__main__':      # equivalence test against NATTEN (CPU)
    import natten.functional as N
    torch.manual_seed(0)
    for (L, K, d) in [(37, 5, 1), (37, 5, 3), (64, 7, 4), (11, 5, 2)]:
        q, k, v = (torch.randn(2, 3, L, 8) for _ in range(3)); rpb = torch.randn(3, 2 * K - 1)
        a0 = N.na1d_qk(q, k, kernel_size=K, dilation=d, rpb=rpb); a1 = na1d_qk(q, k, K, d, rpb)
        s = a0.softmax(-1)
        o0 = N.na1d_av(s, v, kernel_size=K, dilation=d); o1 = na1d_av(s, v, K, d)
        print(f'1D L={L} K={K} d={d}: qk écart {(a0 - a1).abs().max():.2e} | av écart {(o0 - o1).abs().max():.2e}')
    for (X, Y, K, d) in [(12, 9, 3, 1), (13, 20, 5, 2), (6, 40, 5, 1)]:
        q, k, v = (torch.randn(1, 2, X, Y, 8) for _ in range(3)); rpb = torch.randn(2, 2 * K - 1, 2 * K - 1)
        a0 = N.na2d_qk(q, k, kernel_size=K, dilation=d, rpb=rpb); a1 = na2d_qk(q, k, K, d, rpb)
        s = a0.softmax(-1)
        o0 = N.na2d_av(s, v, kernel_size=K, dilation=d); o1 = na2d_av(s, v, K, d)
        print(f'2D {X}x{Y} K={K} d={d}: qk écart {(a0 - a1).abs().max():.2e} | av écart {(o0 - o1).abs().max():.2e}')
