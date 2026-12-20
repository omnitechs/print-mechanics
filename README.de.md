# Druckteile mechanisch untersuchen

[English](README.md) · [Nederlands](README.nl.md) · [Deutsch](README.de.md) · [Français](README.fr.md)

Prüfe STL- und OBJ-Geometrie, vergleiche Druckrichtungen und untersuche linear-elastische Lastfälle lokal im Browser.

## Lokal starten

Nutze eine neue Python-3.12-Umgebung. Unter Linux benötigt Gmsh eventuell die GLU-Systembibliothek. Node.js 24 führt die Auswahltests aus.

```sh
python -m pip install -r requirements.txt
python demo.py
python server.py
```

Öffne http://127.0.0.1:3851 auf demselben Rechner. Die Demo prüft einen Quader von 40 × 20 × 10 mm. Stoppe mit Ctrl+C. Betreibe den Dienst nur lokal mit vertrauenswürdigen Dateien. Daten bleiben bis zum Löschen in `jobs/`.

## Erster Vergleich

1. Prüfe Einheiten, Bauteilauswahl und Maße an einem geschlossenen Modell.

2. Wähle die eingespannten Flächen und einen getrennten Lastbereich. Prüfe Lastvektor, Elastizitätsmodul und Querkontraktionszahl.

3. Prüfe die Annahmen, löse und wiederhole mit kleineren Elementen. Vergleiche Verschiebung und Kräftegleichgewicht vor der Bewertung lokaler Spitzen.

4. Wähle anhand der Rangfolge einen physischen Versuch und slice die STL separat.

Kein Tragfähigkeitsnachweis. Das Modell für kleine Dehnungen ignoriert Poren zwischen Bahnen, Schäden, Kriechen und realen Kontakt. Schichtrichtungen dienen der Vorauswahl. Der nichtplanare Betrachter erzeugt nur Forschungspfade ohne Druckeranbindung.

[Solver](engine.py) · [Lokaler Server](server.py) · [Flächenauswahl](web/region-selection.mjs)

## Lokal testen

Führe die Tests nach der Installation im Projektverzeichnis aus.

```sh
python -m unittest discover
python demo.py
node --test test-region-selection.mjs
```

## Herkunft und Dokumentation

Entwickelt von [OmniTechs](https://omnitechs.nl/de) in den Niederlanden. [Zum Leitfaden](https://omnitechs.nl/de/die-ausrichtung-beim-3d-druck-nach-sichtbaren-flaechen-passung)

[Versionen](https://github.com/omnitechs/print-mechanics/releases) · [Mitmachen](CONTRIBUTING.md) · [Zitieren](CITATION.cff) · [MIT-Lizenz](LICENSE)
