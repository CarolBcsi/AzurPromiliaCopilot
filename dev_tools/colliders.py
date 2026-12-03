"""
The static colliders of a world scene from the AzurPromiliaData projection (colliders.json,
colliders/<scene>.npz, decoded from the game's per-scene collider configs): boxes, capsules and collision meshes in
world metres, what the player's body runs into.

The navigation mesh was baked from these same colliders (A* Pathfinding Project: rasterizeColliders, the terrain,
every physics layer but 24 and a few unused ones), so the two mostly agree. The generators use them where the mesh
says nothing: what stands on the mesh's walkable ground anyway (placed after the bake), and what stands between the
two ends of a player link.

    from dev_tools.colliders import Colliders
    colliders = Colliders.load(data, scene)                  # None if the scene has no colliders
    marks, which = colliders.marks(origin, 0.5, top, bottom)  # a collider in the body over the mesh's ground
    tops = colliders.tops(origin, 0.25, mask)                 # per pixel: the colliders' tops and their undersides

Heights: the mesh's polygons lie up to a metre under rough rock and curved structures (recast without a detail
mesh), so the ground is the mesh's height or, if higher, an up-facing collider surface up to GROUND_M over it that is
the first surface of its collider from below (a rock top, the blade of a ramp; not the lid of a box standing on the
ground). Over that ground, a surface between STEP_M and BODY_M, or the inside of a closed solid (an up-facing surface
above, a down-facing one below), is in the body.
"""
import math
import os

import numpy as np

# The mesh's own climb: lower than this over the ground is stepped on
STEP_M = 0.45
# The player's height
BODY_M = 1.7
# An up-facing collider surface up to this much over the mesh's ground, the first of its collider from below, is the
# ground itself (5 % of the rock ground of 新芽山谷 lies 0.45-1.5 m under the rock; a box lid is not ground: its bottom
# comes first)
GROUND_M = 1.5
# Surfaces from this much under the mesh's ground up count for the ground's column
UNDER_M = 0.5
KIND_BOX, KIND_SPHERE, KIND_MESH, KIND_CAPSULE = 0, 1, 2, 3
# Physics layers left out: 24 has the IK colliders of steps, stairs and platforms (`*_ik_collision`, not baked into
# the mesh), where the feet are put, never in the way (弗利斯城邦's stairs: the game's characters walk over them)
IGNORED_LAYERS = (24,)
# Pixels a side of the square tiles the raster is worked in, and (triangle, pixel) pairs per step
TILE = 256
CHUNK = 1_000_000


class Colliders:
    def __init__(self, arrays):
        """
        Args:
            arrays: the arrays of colliders/<scene>.npz
        """
        self.kind = np.asarray(arrays['kind']).astype(np.int64)
        self.matrix = np.asarray(arrays['matrix'], np.float64)
        self.mesh = np.asarray(arrays['mesh']).astype(np.int64)
        self.centre = np.asarray(arrays['center'], np.float64)
        self.size = np.asarray(arrays['size'], np.float64)
        self.radius = np.asarray(arrays['radius'], np.float64)
        self.length = np.asarray(arrays['height'], np.float64)
        self.direction = np.asarray(arrays['direction']).astype(np.int64)
        self.count = len(self.kind)
        layer = np.asarray(arrays['layer']) if 'layer' in arrays else np.zeros(self.count, np.int64)
        self.ignored = np.isin(layer, IGNORED_LAYERS)
        self.vertex_starts = np.asarray(arrays['mesh_vertex_starts']).astype(np.int64)
        self.triangle_starts = np.asarray(arrays['mesh_triangle_starts']).astype(np.int64)
        self.vertices = np.asarray(arrays['mesh_vertices'], np.float64)
        self.triangles = np.asarray(arrays['mesh_triangles']).astype(np.int64)
        # The world box of each collider (x0, z0, x1, z1), from the corners of its mesh's or shape's own box
        self.box = np.zeros((self.count, 4))
        for n in range(self.count):
            corners = self._corners(n) @ self.matrix[n][:, :3].T + self.matrix[n][:, 3]
            self.box[n] = corners[:, 0].min(), corners[:, 2].min(), corners[:, 0].max(), corners[:, 2].max()

    @classmethod
    def load(cls, data, scene):
        """
        Args:
            data (Data): the projection
            scene (int):

        Returns:
            Colliders: None if the projection has no colliders for the scene
        """
        if not os.path.exists(os.path.join(data.folder, 'colliders.json')):
            return None
        record = next((r for r in data.load('colliders') if r['scene'] == scene and r['status'] == 'exported'), None)
        if record is None:
            return None
        with np.load(os.path.join(data.folder, record['file'])) as archive:
            return cls({key: archive[key] for key in archive.files})

    def _corners(self, n):
        """The 8 corners of the own box of collider n, in its own frame"""
        signs = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], np.float64)
        if self.kind[n] == KIND_MESH:
            k = self.mesh[n]
            v = self.vertices[self.vertex_starts[k]:self.vertex_starts[k + 1]]
            lo, hi = v.min(axis=0), v.max(axis=0)
            return (lo + hi) / 2 + signs * (hi - lo) / 2
        if self.kind[n] == KIND_BOX:
            return self.centre[n] + signs * self.size[n] / 2
        ext = np.full(3, self.radius[n])
        if self.kind[n] == KIND_CAPSULE:
            ext[self.direction[n]] = max(self.length[n] / 2, self.radius[n])
        return self.centre[n] + signs * ext

    """
    Surfaces over the centres of raster pixels
    """

    def tiles(self, origin, res, mask):
        """
        The raster in tiles of TILE pixels, with where the vertical lines through the centres of the `mask` pixels
        meet the colliders.

        Args:
            origin: world (x, z) of the north-west corner of the raster, row 0 at the north
            res: metres a pixel
            mask: bool (height, width), the pixels to look at

        Yields:
            tuple: (j0, i0, h, w) the tile, then per surface: int64 pixel in the tile (j * w + i), float64 height,
                bool faces up, int64 collider
        """
        height, width = mask.shape
        ox, oz = origin
        for j0 in range(0, height, TILE):
            for i0 in range(0, width, TILE):
                sub = mask[j0:j0 + TILE, i0:i0 + TILE]
                if not sub.any():
                    continue
                h, w = sub.shape
                x0, x1 = ox + i0 * res, ox + (i0 + w) * res
                z1, z0 = oz - j0 * res, oz - (j0 + h) * res
                near = np.nonzero((self.box[:, 0] <= x1) & (self.box[:, 2] >= x0)
                                  & (self.box[:, 1] <= z1) & (self.box[:, 3] >= z0) & ~self.ignored)[0]
                if not len(near):
                    continue
                origin_tile = (x0, z1)
                parts = [self._mesh_surfaces(origin_tile, res, sub, near[self.kind[near] == KIND_MESH]),
                         self._primitive_surfaces(origin_tile, res, sub, near[self.kind[near] != KIND_MESH])]
                yield (j0, i0, h, w), *(np.concatenate([p[k] for p in parts]) for k in range(4))

    def _mesh_surfaces(self, origin, res, mask, colliders):
        height, width = mask.shape
        ox, oz = origin
        empty = (np.zeros(0, np.int64), np.zeros(0), np.zeros(0, bool), np.zeros(0, np.int64))
        if not len(colliders):
            return empty
        parts, owners = [], []
        for n in colliders.tolist():
            k = self.mesh[n]
            m = self.matrix[n]
            world = self.vertices[self.vertex_starts[k]:self.vertex_starts[k + 1]] @ m[:, :3].T + m[:, 3]
            tri = world[self.triangles[self.triangle_starts[k]:self.triangle_starts[k + 1]]]
            # Facing: the outward normal cross(b - a, c - a), the other way round where the transform mirrors
            if np.linalg.det(m[:, :3]) < 0:
                tri = tri[:, [0, 2, 1]]
            parts.append(tri)
            owners.append(np.full(len(tri), n, np.int64))
        tri = np.concatenate(parts)
        owner = np.concatenate(owners)
        a = tri[:, 0]
        v0, v1 = tri[:, 1] - a, tri[:, 2] - a
        # Area in plan, its sign the facing: cross(v0, v1).y = v0.z v1.x - v0.x v1.z = -den
        den = v0[:, 0] * v1[:, 2] - v1[:, 0] * v0[:, 2]
        lo, hi = tri[:, :, [0, 2]].min(axis=1), tri[:, :, [0, 2]].max(axis=1)
        # The pixel centres inside the box of each triangle
        i0 = np.maximum(np.ceil((lo[:, 0] - ox) / res - 0.5), 0).astype(np.int64)
        i1 = np.minimum(np.floor((hi[:, 0] - ox) / res - 0.5), width - 1).astype(np.int64)
        j0 = np.maximum(np.ceil((oz - hi[:, 1]) / res - 0.5), 0).astype(np.int64)
        j1 = np.minimum(np.floor((oz - lo[:, 1]) / res - 0.5), height - 1).astype(np.int64)
        w, h = i1 - i0 + 1, j1 - j0 + 1
        sel = np.nonzero((w > 0) & (h > 0) & (np.abs(den) > 1e-9))[0]
        # Only triangles over a pixel of the mask (a summed-area table of it)
        table = np.zeros((height + 1, width + 1), np.int64)
        table[1:, 1:] = np.cumsum(np.cumsum(mask, axis=0), axis=1)
        inside = table[j1[sel] + 1, i1[sel] + 1] - table[j0[sel], i1[sel] + 1] - table[j1[sel] + 1, i0[sel]] \
            + table[j0[sel], i0[sel]]
        sel = sel[inside > 0]
        count = (w * h)[sel]
        result = ([], [], [], [])
        begin = 0
        while begin < len(sel):
            end = begin + max(1, int(np.searchsorted(np.cumsum(count[begin:]), CHUNK)))
            t_sel, c = sel[begin:end], count[begin:end]
            t = np.repeat(t_sel, c)
            local = np.arange(int(c.sum())) - np.repeat(np.cumsum(c) - c, c)
            ii = i0[t] + local % w[t]
            jj = j0[t] + local // w[t]
            keep = mask[jj, ii]
            t, ii, jj = t[keep], ii[keep], jj[keep]
            px = ox + (ii + 0.5) * res - a[t, 0]
            pz = oz - (jj + 0.5) * res - a[t, 2]
            u = (px * v1[t, 2] - v1[t, 0] * pz) / den[t]
            v = (v0[t, 0] * pz - px * v0[t, 2]) / den[t]
            hit = (u >= 0) & (v >= 0) & (u + v <= 1)
            t, ii, jj, u, v = t[hit], ii[hit], jj[hit], u[hit], v[hit]
            result[0].append(jj * width + ii)
            result[1].append(a[t, 1] + u * v0[t, 1] + v * v1[t, 1])
            result[2].append(den[t] < 0)
            result[3].append(owner[t])
            begin = end
        if not result[0]:
            return empty
        return tuple(np.concatenate(r) for r in result)

    def _primitive_surfaces(self, origin, res, mask, colliders):
        """Boxes and capsules as two surfaces over each pixel centre they cover: the bottom (down) and the top (up)"""
        height, width = mask.shape
        ox, oz = origin
        pixels, heights, ups, owners = [], [], [], []
        for n in colliders.tolist():
            x0, z0, x1, z1 = self.box[n]
            i0 = max(int(math.ceil((x0 - ox) / res - 0.5)), 0)
            i1 = min(int(math.floor((x1 - ox) / res - 0.5)), width - 1)
            j0 = max(int(math.ceil((oz - z1) / res - 0.5)), 0)
            j1 = min(int(math.floor((oz - z0) / res - 0.5)), height - 1)
            if i1 < i0 or j1 < j0:
                continue
            jj, ii = np.nonzero(mask[j0:j1 + 1, i0:i1 + 1])
            if not len(ii):
                continue
            ii, jj = ii + i0, jj + j0
            lo, hi = self._column(n, ox + (ii + 0.5) * res, oz - (jj + 0.5) * res)
            ok = lo <= hi
            if not ok.any():
                continue
            p = (jj * width + ii)[ok]
            pixels += [p, p]
            heights += [lo[ok], hi[ok]]
            ups += [np.zeros(len(p), bool), np.ones(len(p), bool)]
            owners.append(np.full(2 * len(p), n, np.int64))
        if not pixels:
            return np.zeros(0, np.int64), np.zeros(0), np.zeros(0, bool), np.zeros(0, np.int64)
        return np.concatenate(pixels), np.concatenate(heights), np.concatenate(ups), np.concatenate(owners)

    def _column(self, n, x, z):
        """
        Returns:
            np.ndarray, np.ndarray: the heights where the vertical lines at (x, z) enter and leave the box or capsule
                n, lo > hi where they miss it
        """
        m = self.matrix[n]
        rot = m[:, :3]
        centre = self.centre[n]
        if self.kind[n] == KIND_BOX:
            # The line P(y) = (x, y, z) in the box's own frame: L(y) = A + y B, each axis within half the size
            inverse = np.linalg.inv(rot)
            a = (np.stack([x, np.zeros_like(x), z], axis=1) - m[:, 3]) @ inverse.T - centre
            b = inverse[:, 1]
            half = self.size[n] / 2
            lo, hi = np.full(len(x), -np.inf), np.full(len(x), np.inf)
            for k in range(3):
                if abs(b[k]) < 1e-9:
                    out = np.abs(a[:, k]) > half[k]
                    lo[out], hi[out] = np.inf, -np.inf
                    continue
                t0, t1 = (-half[k] - a[:, k]) / b[k], (half[k] - a[:, k]) / b[k]
                lo, hi = np.maximum(lo, np.minimum(t0, t1)), np.minimum(hi, np.maximum(t0, t1))
            return lo, hi
        # A capsule (a sphere: one of no length): the nearest point of its axis in plan; the radius in the world from
        # the largest scale across the axis
        direction = self.direction[n]
        axis = np.zeros(3)
        capsule = self.kind[n] == KIND_CAPSULE
        if capsule:
            axis[direction] = max(self.length[n] / 2 - self.radius[n], 0.)
        p0, p1 = rot @ (centre - axis) + m[:, 3], rot @ (centre + axis) + m[:, 3]
        scales = np.linalg.norm(rot, axis=0)
        r = self.radius[n] * (np.delete(scales, direction).max() if capsule else scales.max())
        d = p1 - p0
        plan = d[0] ** 2 + d[2] ** 2
        t = np.zeros(len(x)) if plan < 1e-9 else np.clip(((x - p0[0]) * d[0] + (z - p0[2]) * d[2]) / plan, 0, 1)
        gap = (x - p0[0] - d[0] * t) ** 2 + (z - p0[2] - d[2] * t) ** 2
        rise = np.sqrt(np.maximum(r * r - gap, 0.))
        if plan < 1e-9:
            lo, hi = min(p0[1], p1[1]) - rise, max(p0[1], p1[1]) + rise
        else:
            y = p0[1] + d[1] * t
            lo, hi = y - rise, y + rise
        miss = gap > r * r
        return np.where(miss, np.inf, lo), np.where(miss, -np.inf, hi)

    """
    What the generators ask
    """

    def marks(self, origin, res, top, bottom):
        """
        Pixels of the mesh's walkable ground with a collider in the body, on every layer of the mesh there.

        Args:
            origin, res: the raster (route_extract.nav_raster)
            top, bottom: float32 heights of the mesh's two layers, nan without ground

        Returns:
            np.ndarray: bool (height, width)
            np.ndarray: int32 (height, width) the collider in the body (on the top layer), -1 where none
        """
        ground = ~np.isnan(top)
        out = np.zeros(top.shape, bool)
        which = np.full(top.shape, -1, np.int32)
        two = ~np.isnan(bottom) & (np.abs(top - bottom) > STEP_M)
        for (j0, i0, h, w), pixel, height, up, owner in self.tiles(origin, res, ground):
            t, b, both = top[j0:j0 + h, i0:i0 + w], bottom[j0:j0 + h, i0:i0 + w], two[j0:j0 + h, i0:i0 + w]
            blocked, found = self._in_body(pixel, height, up, owner, t.ravel().astype(np.float64))
            if both.any():
                under, _ = self._in_body(pixel, height, up, owner, np.where(both, b, t).ravel().astype(np.float64))
                blocked &= under
            out[j0:j0 + h, i0:i0 + w] = blocked.reshape(h, w)
            which[j0:j0 + h, i0:i0 + w] = np.where(blocked, found, -1).reshape(h, w)
        return out, which

    def _in_body(self, pixel, h, up, owner, ground):
        """
        Returns:
            np.ndarray: bool per pixel, a collider in the body of the player standing on the ground there
            np.ndarray: int32 per pixel, which (-1 for none)
        """
        size = len(ground)
        blocked = np.zeros(size, bool)
        which = np.full(size, -1, np.int32)
        g = ground[pixel]
        keep = ~np.isnan(g)
        pixel, h, up, owner, g = pixel[keep], h[keep], up[keep], owner[keep], g[keep]
        if not len(h):
            return blocked, which
        order = np.lexsort((h, owner, pixel))
        pixel, h, up, owner, g = pixel[order], h[order], up[order], owner[order], g[order]
        key = pixel * (self.count + 1) + owner
        start = np.r_[True, key[1:] != key[:-1]]
        group = np.cumsum(start) - 1
        # The first surface of each collider from just under the ground up: facing up and at most GROUND_M over the
        # mesh, it is the ground
        above = np.nonzero(h >= g - UNDER_M)[0]
        first = np.zeros(len(h), bool)
        if len(above):
            first[above[np.r_[True, group[above][1:] != group[above][:-1]]]] = True
        floor = np.where(np.isnan(ground), -np.inf, ground)
        stand = first & up & (h <= g + GROUND_M)
        np.maximum.at(floor, pixel[stand], h[stand])
        f = floor[pixel]
        lo, hi = f + STEP_M, f + BODY_M
        # A surface in the body
        hits = np.nonzero((h > lo) & (h < hi))[0]
        blocked[pixel[hits]] = True
        which[pixel[hits]] = owner[hits]
        # Or the body inside a closed solid: the collider's next surface over the head faces up, its last one under
        # the feet faces down (h is sorted within a group)
        n_groups = int(group[-1]) + 1
        first_over = np.full(n_groups, -1, np.int64)
        last_under = np.full(n_groups, -1, np.int64)
        over = np.nonzero(h >= hi)[0]
        if len(over):
            mark = np.r_[True, group[over][1:] != group[over][:-1]]
            first_over[group[over][mark]] = over[mark]
        under = np.nonzero(h <= lo)[0]
        if len(under):
            mark = np.r_[group[under][1:] != group[under][:-1], True]
            last_under[group[under][mark]] = under[mark]
        closed = np.nonzero((first_over >= 0) & (last_under >= 0))[0]
        closed = closed[up[first_over[closed]] & ~up[last_under[closed]]]
        rows = first_over[closed]
        blocked[pixel[rows]] = True
        which[pixel[rows]] = owner[rows]
        return blocked, which

    def tops(self, origin, res, mask):
        """
        Per pixel of `mask` and collider over it: its highest surface there, its lowest one and whether the lowest
        faces down (an underside: a bridge or a branch overhead).

        Returns:
            dict: pixel (j * width + i of the whole raster) -> list of (top, lowest, lowest faces down)
        """
        width = mask.shape[1]
        out = {}
        for (j0, i0, h, w), pixel, height, up, owner in self.tiles(origin, res, mask):
            if not len(height):
                continue
            order = np.lexsort((height, owner, pixel))
            pixel, height, up, owner = pixel[order], height[order], up[order], owner[order]
            key = pixel * (self.count + 1) + owner
            start = np.nonzero(np.r_[True, key[1:] != key[:-1]])[0]
            end = np.r_[start[1:], len(height)] - 1
            for s, e in zip(start.tolist(), end.tolist()):
                p = int(pixel[s])
                out.setdefault((j0 + p // w) * width + i0 + p % w, []).append(
                    (float(height[e]), float(height[s]), not bool(up[s])))
        return out
