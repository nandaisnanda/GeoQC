"""Engine runtime for the QGIS plugin.

Nothing in this package imports ``qgis``. It finds Python, manages the private
venv, and runs the ``geoqc`` CLI as a subprocess. The engine is never imported.
"""
