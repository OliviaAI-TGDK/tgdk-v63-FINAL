"""
TGDK Sword: Dimensional Foundation Framework with Vector Math
Integrates:
- Dimfo anchor (467202890880)
- Formula: 1×12×24×66440×(3.14^144×12÷9÷7÷4÷3÷1÷(0.0102+0.98))×3.12^4
- Kernel × Substrate × HostPIDs × Aggressors
"""

import math
from dataclasses import dataclass
from typing import List, Tuple, Optional
import numpy as np

# --- Constants ---
DIMFO_ANCHOR = 467202890880
SNAP_DENOM = 66440
EPOCH = 0.01020000076
PIPES_TOTAL = 144

FORMULA_CONSTANT = (
    1 * 12 * 24 * SNAP_DENOM *
    (math.pi ** PIPES_TOTAL * 12 / 9 / 7 / 4 / 3 / 1 / (EPOCH + 0.98)) *
    (3.12 ** 4)
)
NORMALIZED_FORMULA = FORMULA_CONSTANT / (10 ** 200)

def _pad_to(a: List[float], b: List[float]) -> Tuple[List[float], List[float]]:
    """TGDK fix: pad shorter vector with 0.0 to match longer"""
    max_len = max(len(a), len(b))
    if len(a) < max_len:
        a = a + [0.0] * (max_len - len(a))
    if len(b) < max_len:
        b = b + [0.0] * (max_len - len(b))
    return a, b

@dataclass
class Vector:
    components: List[float]

    def __len__(self):
        return len(self.components)

    def __add__(self, other: "Vector") -> "Vector":
        a, b = _pad_to(self.components, other.components)
        return Vector([x + y for x, y in zip(a, b)])

    def __sub__(self, other: "Vector") -> "Vector":
        a, b = _pad_to(self.components, other.components)
        return Vector([x - y for x, y in zip(a, b)])

    def __mul__(self, scalar: float) -> "Vector":
        return Vector([a * scalar for a in self.components])

    def __rmul__(self, scalar: float) -> "Vector":
        return self.__mul__(scalar)

    def __matmul__(self, other: "Vector") -> float:
        a, b = _pad_to(self.components, other.components)
        return sum(x * y for x, y in zip(a, b))

    def dot(self, other: "Vector") -> float:
        return self @ other

    def norm(self) -> float:
        return math.sqrt(self.dot(self) + 1e-12)

    def normalize(self) -> "Vector":
        n = self.norm()
        return self * (1.0 / n) if n > 1e-12 else Vector([0.0] * len(self.components))

    def rotate(self, angle: float, plane: Tuple[int, int] = (0, 1)) -> "Vector":
        i, j = plane
        if len(self.components) <= max(i, j):
            # auto-pad to fit plane
            needed = max(i, j) + 1 - len(self.components)
            comps = self.components + [0.0] * needed
        else:
            comps = self.components.copy()
        x, y = comps[i], comps[j]
        cos_t, sin_t = math.cos(angle), math.sin(angle)
        comps[i] = x * cos_t - y * sin_t
        comps[j] = x * sin_t + y * cos_t
        return Vector(comps)

    def clip(self, min_val: float = 0.0, max_val: float = 1.0) -> "Vector":
        return Vector([max(min_val, min(max_val, x)) for x in self.components])

    def refract(self, refractive_index: float, normal: "Vector") -> "Vector":
        a, b = _pad_to(self.components, normal.components)
        incident = Vector(a).normalize()
        n = Vector(b).normalize()
        cos_i = -incident.dot(n)
        eta = 1.0 / refractive_index
        k = 1.0 - eta**2 * (1.0 - cos_i**2)
        if k < 0:
            return incident - n * (2.0 * incident.dot(n))
        return incident * eta + n * (eta * cos_i - math.sqrt(k))

    def dimfo_scale(self, scale: float = DIMFO_ANCHOR) -> "Vector":
        return self * (scale / 1e12)

    def formula_scale(self) -> "Vector":
        return self * NORMALIZED_FORMULA

    def kernel_transform(self, kernel: "Vector") -> "Vector":
        a, b = _pad_to(self.components, kernel.components)
        return Vector([x * y for x, y in zip(a, b)])

    def tensor_product(self, *vectors: "Vector") -> "Vector":
        """Fixed: pads all vectors to max dimension, no ValueError"""
        result = self
        for v in vectors:
            result = result.kernel_transform(v)
        return result

@dataclass
class MobiusTransformation:
    a: float = 1.0; b: float = 0.0; c: float = 0.0; d: float = 1.0
    def apply(self, z: complex) -> complex:
        denom = self.c * z + self.d
        if abs(denom) < 1e-12:
            return complex(1e6, 1e6)
        return (self.a * z + self.b) / denom
    def apply_to_vector(self, v: Vector) -> Vector:
        comps = v.components.copy()
        if len(comps) % 2!= 0:
            comps.append(0.0)
        new = []
        for i in range(0, len(comps), 2):
            z = complex(comps[i], comps[i+1])
            t = self.apply(z)
            new.extend([t.real, t.imag])
        return Vector(new)

class AegisMatrix:
    def __init__(self, size: int = 4):
        self.size = size
        self.matrix = np.eye(size)
    def set_matrix(self, matrix):
        if isinstance(matrix, list):
            matrix = np.array(matrix)
        if matrix.shape!= (self.size, self.size):
            raise ValueError(f"Aegis must be {self.size}x{self.size}")
        self.matrix = matrix
    def apply(self, v: Vector) -> Vector:
        orig_len = len(v)
        comps = v.components + [0.0] * max(0, self.size - len(v))
        cut = comps[:self.size]
        result = np.dot(self.matrix, cut)
        if orig_len > self.size:
            result = list(result) + v.components[self.size:]
        else:
            result = list(result)
        return Vector(result)

class TGDKSword:
    def __init__(self):
        self.aegis_matrix = AegisMatrix(4)
        self.mobius = MobiusTransformation()
    def rotate(self, v, angle, plane=(0,1)): return v.rotate(angle, plane)
    def clip(self, v, min_val=0.0, max_val=1.0): return v.clip(min_val, max_val)
    def refract(self, v, ri, normal): return v.refract(ri, normal)
    def dimfo_scale(self, v): return v.dimfo_scale()
    def formula_scale(self, v): return v.formula_scale()
    def mobius_transform(self, v): return self.mobius.apply_to_vector(v)
    def aegis_purge(self, v): return self.aegis_matrix.apply(v)
    def zero_dot_attack(self, v):
        normal = Vector([1.0] + [0.0] * (len(v.components)-1))
        return normal * v.dot(normal)

    def kernel_substrate_hostpids_aggressors(self, kernel, substrate, hostpids, aggressors):
        result = kernel.tensor_product(substrate)
        for h in hostpids or []:
            result = result.tensor_product(h)
        for a in aggressors or []:
            result = result.tensor_product(a)
        return result

    def apply_full_transformation(self, v, kernel=None, substrate=None, hostpids=None, aggressors=None):
        scaled = self.formula_scale(self.dimfo_scale(v))
        rotated = self.rotate(scaled, math.pi/4)
        clipped = self.clip(rotated)
        normal = Vector([1.0] + [0.0] * (len(clipped.components)-1))
        refracted = self.refract(clipped, 1.5, normal)
        mob = self.mobius_transform(refracted)
        aegis = self.aegis_purge(mob)
        zero = self.zero_dot_attack(aegis)
        if kernel and substrate and hostpids and aggressors:
            final = self.kernel_substrate_hostpids_aggressors(kernel, substrate, hostpids, aggressors)
            return zero.tensor_product(final)
        return zero

    def search(self, data, query, threshold=0.9):
        return [v for v in data if query.dot(v) / (query.norm()*v.norm()+1e-8) >= threshold]
    def purge(self, data, threshold=0.1):
        if not data: return []
        ref = data[0]
        return [v for v in data if ref.dot(v) / (ref.norm()*v.norm()+1e-8) >= threshold]
