"""Упаковка закрытого каталога сеанса. Исходные данные остаются на месте."""

import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from bridge.recording import (
    COMPLETE, EPISODES, EPISODES_FILE, FILE, FILES, FORMAT, FORMAT_VERSION, MULTIPLE_PATHS, REASONS,
)
from bridge.recording.validation import journal_events, validate_file
from . import (
    ARCHIVE_DESCRIPTION, ARCHIVE_EXISTS, ARCHIVE_MESSAGE, ARCHIVE_MODE, FILE_CHANGED, FILE_TYPES,
    DIRECTORY, MATCH_ALL, FOLDERS_ARG, INCOMPLETE_MESSAGE, INDENT, JSON_SEPARATORS, JSONL_SUFFIX, LINE_END, MAIN,
    MCAP_GLOB, NO_FILES, NOT_RUN, RECORDINGS, RUN_GLOB, TEXT_ENCODING, ZIP_SUFFIX,
)


def export_events(archive, path, relative):
    with archive.open(relative.with_suffix(JSONL_SUFFIX).as_posix(), ARCHIVE_MODE, force_zip64=True) as output:
        for event in journal_events(path):
            line = json.dumps(event, ensure_ascii=False, separators=JSON_SEPARATORS)
            output.write((line + LINE_END).encode(TEXT_ENCODING))


def pack(folder):
    folder = Path(folder).absolute()
    runs = [folder] if folder.match(RUN_GLOB) else sorted(folder.glob(RUN_GLOB))
    if not folder.is_dir() or not runs or not all(p.is_dir() and not p.is_symlink() for p in runs):
        raise ValueError(NOT_RUN.format(folder))
    destination = folder.with_name(folder.name + ZIP_SUFFIX)
    if destination.exists():
        raise FileExistsError(ARCHIVE_EXISTS.format(destination))
    complete = True
    reports = []
    with TemporaryDirectory(dir=folder.parent) as temp:
        target = Path(temp) / destination.name
        with ZipFile(target, ARCHIVE_MODE, compression=ZIP_DEFLATED) as archive:
            for run in runs:
                if not any(p.is_file() and not p.is_symlink() for p in (run / RECORDINGS).glob(MCAP_GLOB)):
                    reports.append({REASONS: [NO_FILES], EPISODES: [], DIRECTORY: run.name})
                    complete = False
            for path in sorted(folder.rglob(MATCH_ALL)):
                if path.suffix not in FILE_TYPES or path.is_symlink() or not path.is_file():
                    continue
                relative = path.relative_to(folder)
                if relative.as_posix() == EPISODES_FILE:
                    continue
                before = path.stat()
                archive.write(path, relative)
                if path.match(MCAP_GLOB):
                    report = validate_file(path)
                    report[FILE] = relative.as_posix()
                    reports.append(report)
                    if report[REASONS] or not all(row[COMPLETE] for row in report[EPISODES]):
                        complete = False
                    else:
                        export_events(archive, path, relative)
                after = path.stat()
                if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                    raise RuntimeError(FILE_CHANGED.format(path))
            summary = {FORMAT: FORMAT_VERSION, FILES: reports, COMPLETE: complete}
            archive.writestr(EPISODES_FILE, json.dumps(summary, ensure_ascii=False, indent=INDENT) + LINE_END)
        target.rename(destination)
    return destination, complete


def main():
    parser = argparse.ArgumentParser(description=ARCHIVE_DESCRIPTION)
    parser.add_argument(FOLDERS_ARG, nargs=MULTIPLE_PATHS, type=Path)
    status = 0
    for folder in parser.parse_args().folders:
        try:
            path, complete = pack(folder)
            print(ARCHIVE_MESSAGE.format(path))
            if not complete:
                print(INCOMPLETE_MESSAGE, file=sys.stderr)
                status = 1
        except (OSError, RuntimeError, ValueError) as error:
            print(error, file=sys.stderr)
            status = 1
    return status


if __name__ == MAIN:
    sys.exit(main())
