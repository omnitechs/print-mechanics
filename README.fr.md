# Étudier la mécanique d’une pièce

[English](README.md) · [Nederlands](README.nl.md) · [Deutsch](README.de.md) · [Français](README.fr.md)

Examinez la géométrie STL et OBJ, comparez les orientations et simulez des charges en élasticité linéaire dans votre navigateur local.

## Démarrage local

Utilisez un nouvel environnement Python 3.12. Sous Linux, Gmsh peut nécessiter la bibliothèque système GLU. Les tests de sélection utilisent Node.js 24.

```sh
python -m pip install -r requirements.txt
python demo.py
python server.py
```

Ouvrez http://127.0.0.1:3851 sur la même machine. La démo examine un bloc de 40 × 20 × 10 mm. Arrêtez avec Ctrl+C. Gardez le service local et utilisez des fichiers fiables. Les données restent dans `jobs/` jusqu’à leur suppression.

## Première comparaison

1. Vérifiez les unités, les composants sélectionnés et les dimensions d’un modèle fermé.

2. Sélectionnez les faces fixes et une zone de charge distincte. Vérifiez le vecteur de charge, le module de Young et le coefficient de Poisson.

3. Vérifiez les hypothèses, résolvez puis recommencez avec des éléments plus petits. Comparez déplacements et équilibre des réactions avant d’interpréter les pics locaux.

4. Choisissez un essai physique à partir du classement et tranchez le STL séparément.

Aucune certification de charge. Ce modèle en petites déformations ignore les vides entre cordons, les dommages, le fluage et les contacts réels. L’orientation des couches sert à la présélection. La visionneuse non plane produit uniquement des trajectoires de recherche sans liaison avec l’imprimante.

[Solveur](engine.py) · [Serveur local](server.py) · [Sélection des surfaces](web/region-selection.mjs)

## Tests en local

Après installation, lancez les tests à la racine du projet.

```sh
python -m unittest discover
python demo.py
node --test test-region-selection.mjs
```

## Origine et documentation

Développé par [OmniTechs](https://omnitechs.nl/fr) aux Pays-Bas. [Consulter le guide](https://omnitechs.nl/fr/orientation-impression-3d)

[Versions](https://github.com/omnitechs/print-mechanics/releases) · [Contribuer](CONTRIBUTING.md) · [Citer ce logiciel](CITATION.cff) · [Licence MIT](LICENSE)
