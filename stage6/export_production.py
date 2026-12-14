"""Read-only export of production's figures and pictures for chosen chapters, for the Stage 6 comparison.

Runs inside production's ``api`` container, reading its script from stdin:

    gcloud compute ssh gened-backend --zone asia-south1-a --project gen-lang-client-0778291278 --command \\
      'cd /opt/gened/backend/deploy && sudo docker compose --profile cloudsql exec -T api python - <args>' \\
      < stage6/export_production.py > data/production/export.tar.gz

It only reads: one database connection set read-only before any query (a write would be refused by Postgres), and
image files opened for reading from the published-assets volume. It writes nothing on the server: the result, a
gzipped tar of ``export.json`` and the images, goes to stdout.

Arguments: ``--match 'BOOK|GRADE|CHAPTER'``, repeatable (book title matched case-insensitively, as a substring).
"""

from __future__ import annotations

import io
import json
import os
import sys
import tarfile
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

ASSETS = Path(os.environ.get("CORE_PUBLISHED_ASSETS_DIR", "/published-assets")) / "objects"
MAX_IMAGES = 400


def _plain(value):
    if isinstance(value, (UUID, Decimal)):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    raise TypeError(type(value).__name__)


def _matches(argv: list[str]) -> list[tuple[str, int, int]]:
    out = []
    for i, arg in enumerate(argv):
        if arg == "--match":
            book, grade, chapter = argv[i + 1].split("|")
            out.append((book, int(grade), int(chapter)))
    return out


def main() -> None:
    matches = _matches(sys.argv[1:])
    report: dict = {"exported_at": datetime.now().isoformat(), "matches": matches, "errors": []}
    with psycopg.connect(os.environ["CORE_DATABASE_URL"], row_factory=dict_row) as conn:
        conn.read_only = True

        def rows(sql: str, params=()) -> list[dict]:
            try:
                return conn.execute(sql, params).fetchall()
            except psycopg.Error as exc:  # a table this role cannot read: record it, carry on
                conn.rollback()
                report["errors"].append(f"{sql.split()[0:6]}: {exc}"[:400])
                return []

        report["all_sources"] = rows(
            "SELECT source_id, book_title, subject, grade, chapter_ordinal, chapter_title FROM curriculum.partner_sources "
            "ORDER BY book_title, grade, chapter_ordinal"
        )
        sources = []
        for book, grade, chapter in matches:
            sources += rows(
                "SELECT source_id, book_title, edition_label, subject, grade, chapter_ordinal, chapter_title, first_pdf_page, "
                "last_pdf_page, pdf_file_name, pdf_sha256, page_count FROM curriculum.partner_sources "
                "WHERE book_title ILIKE %s AND grade = %s AND chapter_ordinal = %s",
                (f"%{book}%", grade, chapter),
            )
        report["sources"] = sources
        ids = [s["source_id"] for s in sources]
        report["runs"] = rows(
            "SELECT run_id, source_id, state, opened_at FROM visuals.visual_runs WHERE source_id = ANY(%s) AND state = 'current'",
            (ids,),
        )
        runs = [r["run_id"] for r in report["runs"]]
        report["targets"] = rows(
            "SELECT r.source_id, t.target_key, t.state, t.link_basis, t.concept FROM visuals.visual_run_targets t "
            "JOIN visuals.visual_runs r USING (run_id) WHERE t.run_id = ANY(%s) AND t.kind = 'figure' ORDER BY t.target_key",
            (runs,),
        )
        report["candidates"] = rows(
            "SELECT c.id, c.source_id, c.target_key, c.origin, c.state, c.figure_role, c.title, c.image_sha256, "
            "c.code_sha256, c.width, c.height, c.parent_id, c.created_at, c.provenance->>'model' AS model, "
            "c.checks, d.decision, d.reason_codes, d.decided_at "
            "FROM visuals.visual_candidates c LEFT JOIN visuals.visual_decisions d ON d.candidate_id = c.id "
            "WHERE c.source_id = ANY(%s) AND c.kind = 'figure' ORDER BY c.target_key, c.created_at",
            (ids,),
        )
        shas = [c[k] for c in report["candidates"] for k in ("image_sha256", "code_sha256") if c[k]]
        report["device_images"] = rows(
            "SELECT source, source_sha256, profile, state, image_sha256, width, height, bytes, problems, created_at "
            "FROM visuals.device_images WHERE source_sha256 = ANY(%s)",
            (shas,),
        )
        report["device_readable_marks"] = rows(
            "SELECT * FROM visuals.device_readable_marks WHERE candidate_id = ANY(%s)",
            ([c["id"] for c in report["candidates"]],),
        )
        report["crop_sources"] = rows(
            "SELECT source_id, crop_sha256, page, box FROM visuals.crop_sources WHERE source_id = ANY(%s)", (ids,)
        )

    wanted = {c["image_sha256"] for c in report["candidates"] if c["image_sha256"]}
    wanted |= {d["image_sha256"] for d in report["device_images"] if d["image_sha256"]}
    wanted |= {c["crop_sha256"] for c in report["crop_sources"]}
    report["images_missing"] = []
    with tarfile.open(fileobj=sys.stdout.buffer, mode="w|gz") as tar:
        for sha in sorted(wanted)[:MAX_IMAGES]:
            path = ASSETS / sha
            if not path.is_file():
                report["images_missing"].append(sha)
                continue
            tar.add(path, arcname=f"objects/{sha}")
        data = json.dumps(report, default=_plain, indent=1).encode()
        info = tarfile.TarInfo("export.json")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))


if __name__ == "__main__":
    main()
