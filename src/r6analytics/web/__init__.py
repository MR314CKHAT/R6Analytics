"""Local web application on top of the analysis engine (``python -m r6analytics.web``).

Standard library only, like the rest of the engine: ``http.server`` for the API and
the static frontend, ``sqlite3`` for the local database, ``gzip``/``json`` for the
stored round payloads. The frontend is a no-build single-page app (ES modules with
a vendored copy of Preact + htm, see ``static/vendor``).

Boundaries (docs/WEBAPP.md):

* the server binds to 127.0.0.1 only and never uploads anything;
* replay folders are read only under the configured replay roots;
* every number shown comes from a stored round payload or the analysis document -
  nothing is invented, missing data is reported as missing.
"""
