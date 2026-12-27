"""Orders of the atoms. An order is a list of the atom indices of the molecule."""


def by_element(order, numbers):
    """Heaviest element first; atoms of one element keep their order."""
    return sorted(order, key=lambda i: -numbers[i])


def hydrogens_last(order, numbers):
    return sorted(order, key=lambda i: numbers[i] == 1)


def hydrogens_after_parent(order, numbers, bonds):
    """Each hydrogen behind the heavy atom it is bonded to."""
    result, done = [], set()
    children = {}
    for i in order:
        if numbers[i] == 1:
            parent = next((x for x in order if x in bonds[i] and numbers[x] != 1), None)
            if parent is not None:
                children.setdefault(parent, []).append(i)
                done.add(i)
    for i in order:
        if i not in done:
            result += [i, *children.get(i, ())]
    return result


def along_bonds(order, numbers, bonds, start=None):
    """Follow the bonds from *start*, each atom with its hydrogens, fragment by fragment.

    Every atom but the first of a fragment then has a bonded atom before it.
    """
    rank = {atom: n for n, atom in enumerate(order)}
    result, seen = [], set()
    for first in ([start] if start is not None else []) + list(order):
        stack = [first]
        while stack:
            atom = stack.pop()
            if atom in seen:
                continue
            seen.add(atom)
            result.append(atom)
            around = sorted((x for x in bonds[atom] if x not in seen), key=rank.get)
            # The last one pushed is the next one visited: hydrogens, then the chain.
            stack += [x for x in reversed(around) if numbers[x] != 1]
            stack += [x for x in reversed(around) if numbers[x] == 1]
    return result


def move(order, atoms, position):
    """Put *atoms*, in their present order, before the atom that is at *position*."""
    atoms = set(atoms)
    moved = [i for i in order if i in atoms]
    before = [i for i in order[:position] if i not in atoms]
    after = [i for i in order[position:] if i not in atoms]
    return before + moved + after


def step(order, atoms, direction):
    """Move *atoms* one place up (-1) or down (+1); a block stops at the end."""
    atoms, result = set(atoms), list(order)
    if direction > 0:
        return step(result[::-1], atoms, -1)[::-1]
    for n in range(1, len(result)):
        if result[n] in atoms and result[n - 1] not in atoms:
            result[n - 1], result[n] = result[n], result[n - 1]
    return result
