"""Private, single-shot document parser. No database or model startup."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# Development checkouts keep the shared contracts beside the Agent package;
# installed builds provide the kiara-shared wheel instead.
SHARED = ROOT.parent / 'shared'
if SHARED.is_dir():
    sys.path.insert(0, str(SHARED))


def main():
    request = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    try:
        from app.services.document_sandbox import worker
        from app.services.parser_permissions import restrict_parser
        restrict_parser(Path.cwd().resolve(), Path(__file__).resolve().parents[1])
        response = {'ok': True, 'items': worker(request)}
    except (ValueError, OSError, MemoryError, RuntimeError) as exc:
        response = {'ok': False, 'error': str(exc)[:500] or 'Capacité d’extraction dépassée'}
    Path(request['result']).write_text(json.dumps(response, ensure_ascii=False), encoding='utf-8')


if __name__ == '__main__':
    main()
