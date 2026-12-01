#!/usr/bin/env bash
# Roda o pytest com o Python do QGIS (GDAL 3.9); o pytest vem do .venv do projeto.
cd "$(dirname "$0")/.."
"/c/Program Files/QGIS 3.34.8/bin/python-qgis-ltr.bat" tests/_pytest_qgis.py "$@"
