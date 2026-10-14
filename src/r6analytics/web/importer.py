"""Background import of replay folders into the store.

A folder is either one match (it contains ``*.rec`` files) or a root with match
folders in it. Every round is decoded by the own adapter (the same code the CLI
uses), summarized (`summaries.py`) and stored in one transaction; a failing file
is logged and skipped, it never stops the import. After the rounds of a match are
in, the analysis document (`analysis/match_analysis.py`) is built from the stored
payloads - the replay files are not read a second time.
"""

from __future__ import annotations

import threading
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from ..analysis.match_analysis import analyze_match
from ..config.models import Config
from ..ingest.base import ParserIdentity, RawRound
from ..ingest.own_adapter import OwnDecoderAdapter
from ..io.json_out import to_document
from ..model.facts import Provenance
from .store import Store
from .summaries import event_rows, player_round_rows, position_rows, round_summary


class StoredParser:
    """`ReplayParser` that serves rounds already in the database (for the analysis)."""

    def __init__(self, rounds: list[RawRound], identity: ParserIdentity) -> None:
        self._rounds = rounds
        self._identity = identity

    @property
    def identity(self) -> ParserIdentity:
        return self._identity

    def available(self) -> bool:
        return True

    def parse_round(self, path: Path) -> RawRound:
        for r in self._rounds:
            if r.source_path == path:
                return r
        raise KeyError(path)

    def parse_match(self, root: Path) -> list[RawRound]:
        return sorted(self._rounds, key=lambda r: (int(r.payload.get("roundNumber") or 0), r.filename))


def match_folders(root: Path) -> list[Path]:
    """The match folders under *root* (or *root* itself when it holds the .rec files)."""
    if any(root.glob("*.rec")):
        return [root]
    return sorted(p for p in root.iterdir() if p.is_dir() and any(p.glob("*.rec")))


@dataclass
class ImportProgress:
    status: str = "idle"  # idle | running | done | cancelled | error
    folders: list[str] = field(default_factory=list)
    folder_index: int = 0
    current_folder: str | None = None
    current_file: str | None = None
    files_total: int = 0
    files_done: int = 0
    files_skipped: int = 0
    matches_done: int = 0
    errors: list[str] = field(default_factory=list)
    started_at: str | None = None
    finished_at: str | None = None
    message: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


def analysis_document(store: Store, match_pk: int, config: Config, folder: Path) -> tuple[dict[str, Any] | None, str | None]:
    """Build the analysis document from the stored payloads (names included: local use)."""
    identity = OwnDecoderAdapter(config).identity
    rounds = [
        RawRound(source_path=Path(path), payload=payload, parser=identity, provenance=Provenance.REAL_REPLAY, quality=quality)
        for payload, path, quality in store.match_payloads(match_pk)
    ]
    if not rounds:
        return None, "no rounds stored"
    try:
        analysis = analyze_match(folder, config=config, parser=StoredParser(rounds, identity))
        return to_document(analysis, include_player_ids=True), None
    except Exception as exc:  # noqa: BLE001 - the error is stored and shown, never raised into the server
        return None, f"{type(exc).__name__}: {exc}"


class ImportJob(threading.Thread):
    def __init__(self, store: Store, config: Config, folders: list[Path], *, force: bool = False, on_done: Callable[[], None] | None = None) -> None:
        super().__init__(name="r6a-import", daemon=True)
        self.store = store
        self.config = config
        self.folders = folders
        self.force = force
        self.progress = ImportProgress(folders=[str(f) for f in folders])
        self._cancel = threading.Event()
        self._on_done = on_done

    def cancel(self) -> None:
        self._cancel.set()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def run(self) -> None:
        from .store import now_iso

        p = self.progress
        p.status = "running"
        p.started_at = now_iso()
        adapter = OwnDecoderAdapter(self.config)
        decoder = f"{adapter.identity.name} {adapter.identity.version} ({adapter.identity.kind})"
        try:
            known = {} if self.force else self.store.existing_files()
            matches: list[Path] = []
            for root in self.folders:
                matches.extend(match_folders(root))
            files = [(m, f) for m in matches for f in sorted(m.glob("*.rec"))]
            p.files_total = len(files)
            for index, match_folder in enumerate(matches):
                if self.cancelled:
                    break
                p.folder_index = index
                p.current_folder = str(match_folder)
                self._import_match(match_folder, adapter, decoder, known)
            p.status = "cancelled" if self.cancelled else "done"
        except Exception as exc:  # noqa: BLE001
            p.status = "error"
            p.message = f"{type(exc).__name__}: {exc}"
            p.errors.append(traceback.format_exc(limit=3))
        finally:
            p.finished_at = now_iso()
            p.current_file = None
            if self._on_done:
                self._on_done()

    def _import_match(self, folder: Path, adapter: OwnDecoderAdapter, decoder: str, known: dict[str, tuple[int | None, float | None]]) -> None:
        p = self.progress
        files = sorted(folder.glob("*.rec"))
        import_id = self.store.log_import_start(str(folder), len(files))
        match_pk: int | None = None
        done_here = skipped_here = 0
        errors_here: list[str] = []
        for path in files:
            if self.cancelled:
                break
            p.current_file = path.name
            stat = path.stat()
            previous = known.get(str(path))
            if previous is not None and previous == (stat.st_size, stat.st_mtime):
                p.files_skipped += 1
                skipped_here += 1
                p.files_done += 1
                continue
            try:
                raw = adapter.parse_round(path)
                payload = raw.payload
                summary = round_summary(payload)
                match_id = summary.get("match_id") or f"folder:{folder.name}"
                with self.store.write_lock(), self.store.connect() as conn:
                    match_pk = self.store.upsert_match(conn, match_id, str(folder), summary, decoder)
                    self.store.replace_round(
                        conn, match_pk, summary, payload,
                        path=str(path), filename=path.name, file_size=stat.st_size, file_mtime=stat.st_mtime, quality=raw.quality,
                        player_rows=player_round_rows(payload), event_rows=event_rows(payload), position_rows=position_rows(payload),
                    )
                    self.store.finish_match(conn, match_pk)
                done_here += 1
            except Exception as exc:  # noqa: BLE001 - one bad file must not stop the import
                message = f"{path.name}: {type(exc).__name__}: {exc}"
                p.errors.append(message)
                errors_here.append(message)
            p.files_done += 1
            self.store.log_import_update(import_id, files_done=done_here, files_skipped=skipped_here, errors=errors_here)
        if match_pk is None and not self.cancelled and skipped_here:
            # every file was already imported: find the match by any of its files
            with self.store.connect() as conn:
                row = conn.execute("SELECT match_pk FROM rounds WHERE path = ?", (str(files[0]),)).fetchone()
            match_pk = int(row[0]) if row else None
        if match_pk is not None and (done_here or self.force or self._needs_analysis(match_pk)) and not self.cancelled:
            document, error = analysis_document(self.store, match_pk, self.config, folder)
            self.store.set_analysis(match_pk, document, error)
            if error:
                errors_here.append(f"analysis: {error}")
                p.errors.append(f"{folder.name}: analysis: {error}")
        p.matches_done += 1
        self.store.log_import_update(import_id, status="cancelled" if self.cancelled else "done", files_done=done_here, files_skipped=skipped_here, errors=errors_here, finished=True)

    def _needs_analysis(self, match_pk: int) -> bool:
        with self.store.connect() as conn:
            row = conn.execute("SELECT analysis_json IS NULL AND analysis_error IS NULL FROM matches WHERE id = ?", (match_pk,)).fetchone()
        return bool(row and row[0])
