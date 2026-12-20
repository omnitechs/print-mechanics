# Mechanica van een print onderzoeken

[English](README.md) · [Nederlands](README.nl.md) · [Deutsch](README.de.md) · [Français](README.fr.md)

Bekijk STL- en OBJ-geometrie, vergelijk printrichtingen en verken lineair-elastische belastingen in je lokale browser.

## Lokaal starten

Gebruik een nieuwe Python 3.12-omgeving. Op Linux kan Gmsh de GLU-systeembibliotheek nodig hebben. Gebruik Node.js 24 voor de selectietests.

```sh
python -m pip install -r requirements.txt
python demo.py
python server.py
```

Open http://127.0.0.1:3851 op dezelfde computer. De demo onderzoekt een blok van 40 × 20 × 10 mm. Stop met Ctrl+C. Houd de dienst lokaal en gebruik vertrouwde bestanden. Gegevens blijven in `jobs/` tot je ze verwijdert.

## Eerste vergelijking

1. Controleer bij een gesloten model de eenheden, geselecteerde componenten en maten.

2. Selecteer de vaste vlakken en een afzonderlijk belastingsgebied. Controleer krachtvector, elasticiteitsmodulus en dwarscontractiecoëfficiënt.

3. Controleer aannames en reken opnieuw met kleinere elementen. Vergelijk verplaatsing en evenwicht van reactiekrachten vóór je pieken beoordeelt.

4. Kies met de rangschikking een fysieke proef en slice de STL apart.

Geen bewijs van draagkracht. Het model voor kleine vervormingen negeert holtes tussen banen, schade, kruip en werkelijk contact. Laagrichtingen dienen als voorselectie. De niet-vlakke viewer levert alleen onderzoekspaden en heeft geen printerverbinding.

[Rekenkern](engine.py) · [Lokale server](server.py) · [Vlakselectie](web/region-selection.mjs)

## Lokaal testen

Voer na de installatie deze opdrachten uit in de hoofdmap van het project.

```sh
python -m unittest discover
python demo.py
node --test test-region-selection.mjs
```

## Herkomst en documentatie

Ontwikkeld door [OmniTechs](https://omnitechs.nl/) in Nederland. [Lees de handleiding](https://omnitechs.nl/kennisbank/3d-printorientatie-kiezen-zichtzijde-en-belasting-bespreken)

[Versies](https://github.com/omnitechs/print-mechanics/releases) · [Bijdragen](CONTRIBUTING.md) · [Citeren](CITATION.cff) · [MIT-licentie](LICENSE)
