"""Bounded document extraction subprocess, input is raw bytes on stdin."""
import json
import sys
from workspace import DocumentValidationError, MAX_FILE, extract


if __name__=='__main__':
    try:
        result={'pages':extract(sys.argv[1],sys.stdin.buffer.read(MAX_FILE+1))}
    except DocumentValidationError as error:
        result={'error':str(error)}
    except Exception as error:
        print(f'{type(error).__name__}: extraction interrompue', file=sys.stderr)
        sys.exit(1)
    sys.stdout.buffer.write(json.dumps(result,ensure_ascii=False).encode('utf-8'))
