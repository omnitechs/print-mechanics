# Print Mechanics Lab

[English](README.md) · [Nederlands](README.nl.md) · [Deutsch](README.de.md) · [Français](README.fr.md)

Inspect STL and OBJ geometry, compare build orientations and explore linear elastic load cases in a local browser workbench.



## Start locally

Use a fresh Python 3.12 environment. Linux users may need the system GLU library for Gmsh. Node.js 24 runs the selection tests.

```sh
python -m pip install -r requirements.txt
python demo.py
python server.py
```

Open http://127.0.0.1:3851 on the same machine. The demo inspects a generated 40 × 20 × 10 mm block. Stop with Ctrl+C. Keep the listener local and use trusted files. Job data remains in `jobs/` until you remove it.

## A useful first comparison

1. Inspect a watertight part. Confirm units, component selection and dimensions.
2. Select faces where the part is fixed and a separate area where the load acts. Check the load vector, elastic modulus and Poisson ratio.
3. Review assumptions and solve. Repeat with a smaller element size. Compare displacement and reaction balance before interpreting local peaks.
4. Use orientation rankings to choose a physical coupon test. Slice the selected STL separately.

**Can I use the stress values as a load rating?** No. This small-strain reference model omits bead voids, damage, creep and real joint contact. A layer-direction comparison is a screening tool. The nonplanar viewer produces research paths only and has no printer connection.

The [solver](engine.py), [local HTTP boundary](server.py) and [surface picker](web/region-selection.mjs) can be inspected independently.

## Test locally

Run from the repository root after installing the dependencies above.

```sh
python -m unittest discover
python demo.py
node --test test-region-selection.mjs
```

## Source and further reading

Built by [OmniTechs](https://omnitechs.nl/) in the Netherlands. [Read the workshop guide on print orientation](https://omnitechs.nl/en/knowledge-base/choose-3d-print-orientation).

[Download a release](https://github.com/omnitechs/print-mechanics/releases) · [Contribute](CONTRIBUTING.md) · [Cite this software](CITATION.cff) · [MIT license](LICENSE)
