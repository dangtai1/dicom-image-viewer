"""Camera-projected lasso edits, packed independently of source HU voxels."""

from dataclasses import dataclass
import zlib

import numpy as np

CHUNK_VOXELS = 262144  # Byte aligned; bound projection scratch space independently of volume size.
MAX_POINTS = 2048
MAX_RASTER = 2048


class ClipCancelled(Exception):
    """The dataset or gesture that owned this projection is no longer current."""


@dataclass(frozen=True)
class LassoProjection:
    shape: tuple[int, int, int]
    extent_min: tuple[int, int, int]
    index_to_clip: np.ndarray
    viewport: tuple[int, int]

    def __post_init__(self):
        matrix = np.array(self.index_to_clip, dtype=np.float64, copy=True)
        if matrix.shape != (4, 4) or not np.isfinite(matrix).all():
            raise ValueError('Camera projection must be a finite 4×4 matrix')
        if len(self.shape) != 3 or any(int(n) != n or n <= 0 for n in self.shape):
            raise ValueError('A nonempty volume shape is required')
        if len(self.extent_min) != 3 or any(int(n) != n for n in self.extent_min):
            raise ValueError('Invalid image extent')
        if len(self.viewport) != 2 or any(int(n) != n or not 1 <= n <= 8192 for n in self.viewport):
            raise ValueError('Viewport size is outside supported bounds')
        matrix.flags.writeable = False
        object.__setattr__(self, 'index_to_clip', matrix)


@dataclass(frozen=True)
class MaskEdit:
    data: bytes
    voxel_count: int
    removed_voxels: int


def _polygon(points):
    polygon = np.asarray(points, dtype=np.float64)
    if polygon.ndim != 2 or polygon.shape[1] != 2 or not 3 <= len(polygon) <= MAX_POINTS:
        raise ValueError('Lasso cần từ 3 đến 2048 điểm')
    if not np.isfinite(polygon).all() or np.any(polygon < 0) or np.any(polygon > 1):
        raise ValueError('Lasso chứa tọa độ không hợp lệ')
    polygon = polygon[np.r_[True, np.any(np.diff(polygon, axis=0) != 0, axis=1)]]
    if len(polygon) > 1 and np.array_equal(polygon[0], polygon[-1]):
        polygon = polygon[:-1]
    vectors = polygon[1:] - polygon[0]
    if len(polygon) < 3 or not np.any(np.abs(vectors[:-1, 0]*vectors[1:, 1] - vectors[:-1, 1]*vectors[1:, 0]) > 1e-12):
        raise ValueError('Đường bao phải tạo thành vùng có diện tích')
    return polygon


def _inside_exact(u, v, polygon, rows, edge_table):
    inside = np.zeros(u.shape, dtype=bool)
    boundary = np.zeros(u.shape, dtype=bool)
    ends = np.roll(polygon, -1, axis=0)
    # A horizontal ray can cross only edges whose Y extent intersects this row.
    # Typical smooth lassos have 2–4 candidates per row, rather than hundreds.
    for slot in range(edge_table.shape[1]):
        indices = edge_table[rows, slot]
        active = indices >= 0
        indices = np.maximum(indices, 0)
        a, b = polygon[indices], ends[indices]
        dx, dy = (b-a).T
        cross = (u-a[:, 0])*dy - (v-a[:, 1])*dx
        boundary |= (active & (np.abs(cross) <= 1e-10) & (u >= np.minimum(a[:, 0], b[:, 0])-1e-10)
                     & (u <= np.maximum(a[:, 0], b[:, 0])+1e-10) & (v >= np.minimum(a[:, 1], b[:, 1])-1e-10)
                     & (v <= np.maximum(a[:, 1], b[:, 1])+1e-10))
        crossing = a[:, 0] + np.divide((v-a[:, 1])*dx, dy, out=np.zeros_like(v), where=dy != 0)
        inside ^= active & ((a[:, 1] > v) != (b[:, 1] > v)) & (u < crossing)
    return inside | boundary


def _raster(polygon, viewport):
    """Fast interior lookup; edge cells are refined analytically, without pixel error."""
    scale = min(1., MAX_RASTER / max(viewport))
    width, height = (max(1, round(n*scale)) for n in viewport)
    grid = np.zeros((height, width), dtype=np.uint8)
    ends = np.roll(polygon, -1, axis=0)
    row_edges = []
    ymin, ymax = np.minimum(polygon[:, 1], ends[:, 1]), np.maximum(polygon[:, 1], ends[:, 1])
    for row in range(height):
        row_edges.append(np.flatnonzero((ymin <= (row+1)/height+1e-10) & (ymax >= row/height-1e-10)))
        y = (row+.5)/height
        active = (polygon[:, 1] > y) != (ends[:, 1] > y)
        a, b = polygon[active], ends[active]
        crossings = np.sort(a[:, 0] + (y-a[:, 1])*(b[:, 0]-a[:, 0])/(b[:, 1]-a[:, 1]))
        for low, high in zip(crossings[::2], crossings[1::2]):
            first = max(0, int(np.ceil(low*width-.5)))
            last = min(width, int(np.floor(high*width-.5))+1)
            grid[row, first:last] = 1
    # Sample edges at <=1/4 cell and dilate by one cell: every cell crossed by
    # an edge is conservatively included, even at corners and for thin polygons.
    for a, b in zip(polygon, ends):
        samples = max(2, int(np.ceil(np.max(np.abs((b-a)*[width, height]))*4))+1)
        positions = a + np.linspace(0, 1, samples)[:, None]*(b-a)
        x, y = np.floor(positions*[width, height]).astype(np.int64).T
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                xx, yy = x+dx, y+dy
                valid = (xx >= 0) & (xx < width) & (yy >= 0) & (yy < height)
                grid[yy[valid], xx[valid]] = 2
    edge_table = np.full((height, max(len(edges) for edges in row_edges)), -1, dtype=np.int32)
    for row, edges in enumerate(row_edges):
        edge_table[row, :len(edges)] = edges
    return grid, edge_table


def prepare_lasso_edit(projection, points, mode, *, visible=None, cancel=None):
    """Return newly removed voxels as compressed bits; never modify the current mask.

    Input points are normalized from the TOP LEFT of the viewport. IJK voxel
    centres are projected through the snapshotted model/view/projection matrix.
    Perspective division, near/far clipping and camera direction are explicit.
    """
    if mode not in ('remove_inside', 'remove_outside'):
        raise ValueError('Unknown freeform clipping operation')
    if cancel is not None and cancel.is_set():
        raise ClipCancelled()
    polygon = _polygon(points)
    raster, edge_table = _raster(polygon, projection.viewport)
    height, width = raster.shape
    nz, ny, nx = projection.shape
    count = int(nx)*int(ny)*int(nz)
    if visible is not None and (visible.shape != projection.shape or visible.dtype != np.uint8):
        raise ValueError('Mask and volume dimensions differ')
    baseline = None if visible is None else visible.reshape(-1)
    packed = np.zeros((count+7)//8, dtype=np.uint8)
    matrix = projection.index_to_clip
    removed = 0
    xmin, ymin, zmin = projection.extent_min
    for start in range(0, count, CHUNK_VOXELS):
        if cancel is not None and cancel.is_set():
            raise ClipCancelled()
        end = min(count, start+CHUNK_VOXELS)
        index = np.arange(start, end, dtype=np.int64)
        x, y, z = index % nx + xmin, (index//nx) % ny + ymin, index//(nx*ny) + zmin
        homogeneous = [matrix[i, 0]*x + matrix[i, 1]*y + matrix[i, 2]*z + matrix[i, 3] for i in range(4)]
        w = homogeneous[3]
        valid = w > 1e-12
        divisor = np.where(valid, w, 1.)
        u = (homogeneous[0]/divisor+1)*.5
        v = (1-homogeneous[1]/divisor)*.5
        depth = homogeneous[2]/divisor
        valid &= (depth >= 0) & (depth <= 1) & (u >= 0) & (u <= 1) & (v >= 0) & (v <= 1)
        rx = np.clip(np.floor(u*width), 0, width-1).astype(np.int64)
        ry = np.clip(np.floor(v*height), 0, height-1).astype(np.int64)
        labels = raster[ry, rx]
        selected = labels == 1
        edge = valid & (labels == 2)
        if np.any(edge):
            selected[edge] = _inside_exact(u[edge], v[edge], polygon, ry[edge], edge_table)
        selected &= valid
        if mode == 'remove_outside':
            selected = ~selected
        if baseline is not None:
            selected &= baseline[start:end] != 0
        removed += int(np.count_nonzero(selected))
        bits = np.packbits(selected, bitorder='little')
        packed[start//8:(end+7)//8] = bits
    if cancel is not None and cancel.is_set():
        raise ClipCancelled()
    return MaskEdit(zlib.compress(packed, level=1), count, removed)
