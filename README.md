# Coordinate Exporter

[![MoleditPy](https://img.shields.io/badge/MoleditPy->=5.0.0-3577F7)](https://github.com/HiroYokoyama/python_molecular_editor)
[![CI](https://github.com/HiroYokoyama/moleditpy_coordinate_exporter/actions/workflows/test.yml/badge.svg)](https://github.com/HiroYokoyama/moleditpy_coordinate_exporter/actions/workflows/test.yml)
[![GitHub Downloads](https://img.shields.io/github/downloads/HiroYokoyama/moleditpy_coordinate_exporter/total)](https://github.com/HiroYokoyama/moleditpy_coordinate_exporter/releases)
![License](https://img.shields.io/badge/license-LGPL--3.0--or--later-blue)

A [MoleditPy](https://github.com/HiroYokoyama/python_molecular_editor) plugin that writes the 3D
structure as Cartesian coordinates or as a Z-matrix to any text file, with the atoms in the order
you want, and reads such files back.

![MoleditPy with the Coordinate Exporter: a Z-matrix of alanine and the new atom numbers in 3D](https://raw.githubusercontent.com/HiroYokoyama/moleditpy_coordinate_exporter/main/img/coordinate_exporter.png)

*Alanine as a Z-matrix. The 3D view shows the new numbers of the atoms.*

## Features

- Presets: XYZ, coordinates only, CSV, GAMESS, and Z-matrices for Gaussian, GAMESS
  (`COORD=ZMT`), ORCA (`* int`, `* gzmt`) and MOPAC
- Columns as tags: drag, add, remove or type them, and save the result as your own preset
- The order of the atoms: drag rows, sort along the bonds, or click the atoms in the 3D view
- Leave atoms out, or write only the selected ones
- Reference atoms of a Z-matrix chosen automatically and changeable by hand
- Å or bohr, number of decimals, separator, lines before and after, any file name and ending
- **Load File...** opens a file with the same presets

![Own columns in the Coordinate Exporter, with an unknown tag in red](https://raw.githubusercontent.com/HiroYokoyama/moleditpy_coordinate_exporter/main/img/tags.png)

*Typed names become blue tags; a name that does not exist becomes a red one.*

## Usage

1. Choose **File ▸ Export ▸ Coordinates or Z-Matrix...**.
2. Choose a preset. The preview shows the file.
3. Change the order if needed. The molecule in MoleditPy is not changed.
4. Press **Save As...** or **Copy**.

### Order of the atoms

Drag the rows, use the buttons, or **Sort**. **Along Bonds** starts at the selected atom and keeps
hydrogens with their atom; it suits a Z-matrix, because every atom then follows one it is bonded to.
**Along Bonds, Hydrogens Last** does so too and refers the angles to the other atoms rather than to
hydrogens.
With **Number by clicking in 3D**, the atoms you click become No. 1, 2, 3 and so on. Clear the box
of an atom to leave it out.

### Columns

Drag a tag to move its column. To add one, use **Add**, or type its name behind the last tag and
press Space. A double click or the minus key changes the sign of X, Y, Z or Dihedral. Changing the
sign of one or three axes, or of the dihedral, gives the mirror image; the window says so.
`"any text"` in quotes writes the same text in every line. **Help** lists all tags.

**Save** keeps the changes in a preset of your own, **Save As...** makes a new one. The presets that
come with the plugin cannot be overwritten.

### Loading

**Load File...** (also **File ▸ Import ▸ Coordinates or Z-Matrix...**) reads a file with the selected
preset, so choose the one that has the columns of the file. The file needs the element and either
X, Y, Z or a complete Z-matrix. MoleditPy asks for the charge and finds the bonds. Dummy atoms of a
Z-matrix are used for the geometry and then left out. Only the first structure of a file is read.

## Limits

- A linear molecule of four or more atoms has no Z-matrix without dummy atoms, which the plugin
  does not add. Use Cartesian coordinates for it.
- The files hold coordinates only, not the keywords, charge or multiplicity of a calculation.

## Installation

Install it through the MoleditPy Plugin Installer, or download it from the
[MoleditPy Plugin Explorer](https://hiroyokoyama.github.io/moleditpy-plugins/explorer/?n=Coordinate+Exporter)
and unpack the zip into your plugins folder.

## Requirements

- MoleditPy 5.0 or later
- numpy, PySide6, rdkit (all provided by MoleditPy)

## Development

Run the tests with `python run_tests.py`. The choice of the reference atoms and the conversion of a
Z-matrix to Cartesian coordinates come from the
[ORCA Input Generator Pro](https://github.com/HiroYokoyama/moleditpy_orca_input_generator_pro)
plugin.

## License

LGPL-3.0-or-later. See [LICENSE](LICENSE), [COPYING](COPYING) and
[LICENSING.md](LICENSING.md).
