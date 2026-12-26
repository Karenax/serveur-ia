"""Préparer un registre de revue depuis deux instantanés SQLite cohérents."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

RULES = "mail-limites-v1"

INVENTORY = """
SELECT s.id, s.project_id, s.sha256, j.revision, j.project_id, j.status,
       json_array_length(s.source_metadata,'$.attachments'),
       (SELECT max(length(a.content_text)) FROM source_artifacts a
        WHERE a.source_id=s.id AND a.kind='body_text'),
       EXISTS (SELECT 1 FROM proposals p WHERE p.source_id=s.id AND
         (p.status IN ('rejected','deferred') OR EXISTS (
          SELECT 1 FROM validation_decisions d WHERE d.proposal_id=p.id
          AND (d.decision != 'accept' OR (p.kind != 'project_attach' AND d.actor != 'auto-default'))))),
       EXISTS (SELECT 1 FROM provenance_links l JOIN knowledge_items k ON k.id=l.knowledge_item_id
               WHERE l.source_id=s.id AND (k.version>1 OR k.supersedes_id IS NOT NULL
                 OR (k.validated_by IS NOT NULL AND k.validated_by!='auto-default') OR k.status='invalidated')),
       EXISTS (SELECT 1 FROM audit_logs a WHERE json_extract(a.payload,'$.source_id')=s.id
               AND json_extract(a.payload,'$.previous_project') IS NOT NULL),
       (SELECT count(*) FROM proposals p WHERE p.source_id=s.id AND p.kind!='project_attach')
FROM sources s LEFT JOIN mail_enrichment_jobs j ON j.source_id=s.id
WHERE s.source_type='email' AND s.status='resolved' AND s.project_id IS NOT NULL
ORDER BY s.id
"""


def readonly(db):
    return sqlite3.connect(db.resolve(strict=True).as_uri() + "?mode=ro", uri=True)


def prepare(brain, erp, output):
    # Le registre est neuf. Une reprise ou une erreur ne peut écraser une revue.
    with closing(readonly(brain)) as source, closing(readonly(erp)) as projects:
        source.execute("BEGIN")
        projects.execute("BEGIN")
        owners = {}
        for project, owner in projects.execute("""
                SELECT b.brain_project_id, o.owner_id FROM brain_links b
                LEFT JOIN project_ownership o ON o.project_id=b.project_id"""):
            owners.setdefault(project, []).append(owner)
        rows = source.execute(INVENTORY)
        with output.open("xb"):
            pass
        try:
            with closing(sqlite3.connect(output)) as register, register:
                register.execute("""CREATE TABLE revue (
                    source_id TEXT PRIMARY KEY, projet TEXT, compte TEXT, empreinte TEXT,
                    revision INTEGER, regles TEXT NOT NULL, longueur_du_corps INTEGER,
                    indices TEXT NOT NULL, statut TEXT NOT NULL, motif TEXT NOT NULL)""")
                counts = {}
                for sid, pid, digest, rev, job_project, job_status, attachments, size, decision, edited, moved, n in rows:
                    matches = owners.get(pid, [])
                    owner = matches[0] if len(matches) == 1 else None
                    reasons = []
                    if not owner:
                        reasons.append("propriétaire absent ou attribution ambiguë")
                    if not rev or job_project != pid or job_status != "completed":
                        reasons.append("révision ou enrichissement antérieur à vérifier")
                    if decision or edited or moved:
                        reasons.append("décision, correction ou réaffectation antérieure")
                    indicators = []
                    if size and size > 48000:
                        indicators.append("corps long")
                    if n == 6:
                        indicators.append("six propositions")
                    if attachments:
                        indicators.append("avec pièces")
                    status = "revue humaine" if reasons else "à comparer sur copie"
                    register.execute("INSERT INTO revue VALUES(?,?,?,?,?,?,?,?,?,?)",
                                     (sid, pid, owner, digest, rev, RULES, size,
                                      ", ".join(indicators), status, ", ".join(reasons)))
                    counts[status] = counts.get(status, 0) + 1
            return counts
        except BaseException:
            output.unlink(missing_ok=True)
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("brain", "erp", "registre"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.brain, args.erp, args.registre), ensure_ascii=False))
