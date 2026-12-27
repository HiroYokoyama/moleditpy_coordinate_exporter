"""Z-matrix of a Cartesian structure and back.

The choice of the reference atoms and ``internal_rows`` come from the ORCA Input
Generator Pro plugin (HiroYokoyama, LGPL-3.0-or-later). No Qt and no RDKit here.
"""

import math
import re

#: Degrees from 0/180 within which three atoms count as being on a line. Such atoms
#: do not define the plane that a dihedral angle needs.
LINEAR_TOLERANCE = 8.0


class ZMatrixError(ValueError):
    """The structure cannot be written as a Z-matrix; the text says what to do."""


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def distance(a, b):
    return math.dist(a, b)


def angle(a, b, c):
    """Angle a-b-c in degrees."""
    u, v = _sub(a, b), _sub(c, b)
    return math.degrees(math.atan2(math.hypot(*_cross(u, v)), _dot(u, v)))


def dihedral(a, b, c, d):
    """Dihedral a-b-c-d in degrees, positive clockwise when seen along b-c (IUPAC)."""
    axis = _sub(c, b)
    n1, n2 = _cross(_sub(b, a), axis), _cross(axis, _sub(d, c))
    y = _dot(_cross(n1, n2), axis) / math.hypot(*axis)
    return math.degrees(math.atan2(y, _dot(n1, n2)))


def bent(value):
    """True when the angle *value* defines a usable plane."""
    return LINEAR_TOLERANCE < value < 180.0 - LINEAR_TOLERANCE


def _references(i, points, bonds):
    """The reference atoms of the atom at *i*."""

    def pick(around, used, corner):
        """The first atom that is not on a line with the two of *corner*.

        Atoms bonded to *around* come first, then the others by distance.
        """
        near = sorted(x for x in bonds.get(around, ()) if x < i and x not in used)
        for x in near:
            if bent(angle(*corner, points[x])):
                return x
        others = [x for x in range(i) if x not in used and x not in near]
        others.sort(key=lambda x: distance(points[x], points[around]))
        for x in others:
            if bent(angle(*corner, points[x])):
                return x
        return (near + others)[0]

    if i == 0:
        return ()
    bonded = [x for x in bonds.get(i, ()) if x < i]
    if bonded:
        one = max(bonded)
    else:
        one = min(range(i), key=lambda x: distance(points[x], points[i]))
    if i == 1:
        return (one,)
    two = pick(one, (one,), (points[i], points[one]))
    if i == 2:
        return (one, two)
    return (one, two, pick(two, (one, two), (points[one], points[two])))


def automatic_references(points, bonds):
    """The reference atoms of every atom, as tuples of earlier indices.

    *bonds* maps an index to its bonded indices. Bonded atoms come first, so that the
    values are bond lengths, bond angles and torsions wherever the order allows it.
    """
    return [_references(i, points, bonds) for i in range(len(points))]


def check_references(index, refs):
    """Raise ZMatrixError unless *refs* are allowed for the atom at *index*."""
    if len(refs) != min(index, 3):
        raise ZMatrixError(f"Atom {index + 1} needs {min(index, 3)} reference atoms.")
    if any(not 0 <= ref < index for ref in refs):
        raise ZMatrixError(
            f"Atom {index + 1} can only refer to atoms above it in the list."
        )
    if len(set(refs)) != len(refs):
        raise ZMatrixError(f"The reference atoms of atom {index + 1} must differ.")


def values(points, references):
    """[(distance, angle, dihedral)] as far as they exist for each atom."""
    result = []
    for i, refs in enumerate(references):
        check_references(i, refs)
        chain = [points[i], *(points[ref] for ref in refs)]
        if refs and distance(chain[0], chain[1]) < 1e-3:
            raise ZMatrixError(
                f"Atoms {refs[0] + 1} and {i + 1} are at the same place."
            )
        row = ()
        if refs:
            row += (distance(chain[0], chain[1]),)
        if len(refs) > 1:
            row += (angle(*chain[:3]),)
        if len(refs) > 2:
            plane = angle(*chain[1:])
            if not 0.5 < plane < 179.5:
                raise ZMatrixError(
                    f"The reference atoms {', '.join(str(r + 1) for r in refs)} of atom "
                    f"{i + 1} are on a line and define no dihedral angle. Choose other "
                    "references or change the order. A linear molecule of four or more "
                    "atoms needs dummy atoms: use Cartesian coordinates for it."
                )
            row += (dihedral(*chain),)
        result.append(row)
    return result


def _number(token):
    return float(token.replace("D", "E").replace("d", "e"))


def internal_rows(lines, variables="", orca_internal=False):
    """[(symbol, x, y, z)] of a Z-matrix of Gaussian or, optionally, ORCA (``* int``)."""
    known = {}
    for line in variables.splitlines():
        match = re.fullmatch(r"\s*([A-Za-z]\w*)\s*(?:=|\s)\s*([-+\d.eEdD]+)\s*", line)
        if match:
            known[match[1].lower()] = _number(match[2])

    def value(token):
        try:
            return _number(token)
        except ValueError:
            sign = -1 if token.startswith("-") else 1
            key = token.lstrip("+-").lower()
            if key not in known:
                raise ValueError("Unresolved variable: " + token) from None
            return sign * known[key]

    def unit(vector):
        length = math.hypot(*vector)
        if length < 1e-10:
            raise ValueError("Degenerate reference plane.")
        return tuple(component / length for component in vector)

    rows = []
    for line in lines:
        parts = line.replace(",", " ").split()
        if not parts:
            continue
        index = len(rows)
        if orca_internal:
            if len(parts) != 7:
                raise ValueError("Unsupported ORCA internal-coordinate row.")
            pairs = zip(parts[1:4], parts[4:7])
            parts = [parts[0]] + [item for pair in pairs for item in pair]
            parts = parts[: 1 + min(index, 3) * 2]
        if len(parts) != 1 + min(index, 3) * 2:
            raise ValueError("Unsupported Z-matrix row.")
        if index == 0:
            point = (0.0, 0.0, 0.0)
        else:
            refs = tuple(int(token) - 1 for token in parts[1::2])
            check_references(index, refs)
            length = value(parts[2])
            origin = rows[refs[0]][1:]
            if index == 1:
                direction = (0.0, 0.0, 1.0)
            else:
                axis = unit(_sub(rows[refs[1]][1:], origin))
                if index == 2:
                    trial = (1.0, 0.0, 0.0) if abs(axis[0]) < 0.9 else (0.0, 1.0, 0.0)
                    normal = unit(_cross(axis, trial))
                else:
                    normal = unit(
                        _cross(axis, _sub(rows[refs[2]][1:], rows[refs[1]][1:]))
                    )
                tangent = _cross(normal, axis)
                bend = math.radians(value(parts[4]))
                turn = math.radians(value(parts[6])) if index > 2 else 0.0
                direction = tuple(
                    math.cos(bend) * a
                    + math.sin(bend) * (math.cos(turn) * t - math.sin(turn) * n)
                    for a, t, n in zip(axis, tangent, normal)
                )
            point = tuple(o + length * d for o, d in zip(origin, direction))
        rows.append((parts[0], *point))
    return rows


def deviation(points, others):
    """Largest distance between equal atoms after the best superposition (no mirroring)."""
    import numpy as np

    a, b = np.array(points, float), np.array(others, float)
    a, b = a - a.mean(axis=0), b - b.mean(axis=0)
    u, _, vt = np.linalg.svd(a.T @ b)
    flip = np.diag([1.0, 1.0, np.sign(np.linalg.det(u @ vt)) or 1.0])
    return float(np.linalg.norm(a @ (u @ flip @ vt) - b, axis=1).max())
