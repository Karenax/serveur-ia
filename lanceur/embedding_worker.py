"""Private, offline EG2 worker with explicit GPU selection and CPU recovery."""
import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
import threading
import time
from http.server import BaseHTTPRequestHandler
from http_boundary import BoundedHTTPServer, json_body
from eg2_runtime import ModelRuntime
from embedding_limits import MAX_INPUT_TOKENS, NO_TRUNCATION, EmbeddingInputTooLong, input_tokens


class EmbeddingHTTPServer(BoundedHTTPServer):
    request_timeout = 15


def serve(model_path, token, port, threads, parent, parent_created,device='cpu',gpu_uuid='',
          batch_size=4,memory_limit_mib=2200,minimum_free_mib=1024,cpu_fallback=False,fallback_reason='',
          precision='float32'):
    os.environ['CUDA_VISIBLE_DEVICES'] = gpu_uuid if device=='cuda' else ''
    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
    os.environ['TOKENIZERS_PARALLELISM'] = 'false'
    import psutil
    def watch_parent():
        while True:
            time.sleep(2)
            try:
                process=psutil.Process(parent)
                if abs(process.create_time()-parent_created)>.01:os._exit(0)
                if psutil.Process().memory_info().rss>4*1024**3:os._exit(2)
            except psutil.Error:os._exit(0)
    threading.Thread(target=watch_parent,daemon=True).start()
    import torch
    from sentence_transformers import SentenceTransformer
    torch.set_num_threads(threads)
    torch.set_num_interop_threads(1)
    def load_model(dtype, attention):
        model = SentenceTransformer(str(model_path), device='cpu', local_files_only=True,
            trust_remote_code=False, config_kwargs={'vision_config': None, 'audio_config': None},
            model_kwargs={'torch_dtype': dtype, 'attn_implementation': attention})
        model.max_seq_length = MAX_INPUT_TOKENS
        return model

    def load_cpu_model():
        return load_model(torch.float32, 'eager')

    dtype = torch.float16 if precision == 'float16' else torch.float32
    runtime = ModelRuntime(load_model(dtype, 'sdpa') if device == 'cuda' else load_cpu_model(),
        torch, device, gpu_uuid, memory_limit_mib, minimum_free_mib, cpu_fallback, fallback_reason,
        precision=precision, load_cpu_model=load_cpu_model)
    parameters = sum(p.numel() for p in runtime.model.parameters())
    config_hash = hashlib.sha256((Path(model_path) / 'config.json').read_bytes()).hexdigest()
    guard = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args): pass

        def reply(self, code, value):
            raw = json.dumps(value, allow_nan=False).encode()
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(raw)

        def authorized(self):
            return hmac.compare_digest(self.headers.get('Authorization', ''), 'Bearer ' + token)

        def do_GET(self):
            if not self.authorized(): return self.reply(403, {'error': 'Accès privé.'})
            if self.path != '/health': return self.reply(404, {'error': 'Route inconnue.'})
            self.reply(200, {'service': 'fred-eg2', 'model': 'google/embeddinggemma-2',
                **runtime.status(), 'dimensions': 768, 'config_hash': config_hash,
                'parameters': parameters, 'threads': threads, 'pid': os.getpid()})

        def do_POST(self):
            if not self.authorized(): return self.reply(403, {'error': 'Accès privé.'})
            if self.path != '/embeddings': return self.reply(404, {'error': 'Route inconnue.'})
            if not guard.acquire(blocking=False): return self.reply(429, {'error': 'Moteur occupé.'})
            try:
                data = json_body(self, 2 * 1024 * 1024)
                texts = data.get('texts'); mode = data.get('mode')
                if mode not in ('query', 'document') or not isinstance(texts, list) or not 1 <= len(texts) <= 32:
                    raise ValueError('Lot invalide.')
                if any(not isinstance(s, str) or not s.strip() for s in texts):
                    raise ValueError('Texte invalide.')
                start = time.monotonic()
                # Titles are formatted by Kiara; suppress the model's default prefix.
                prompt = 'task: search result | query: ' if mode == 'query' else ''
                with torch.inference_mode():
                    tokens = input_tokens(runtime.model, texts, prompt)
                    vectors = runtime.encode(texts, prompt=prompt, batch_size=batch_size,
                        normalize_embeddings=True, show_progress_bar=False,
                        processing_kwargs=NO_TRUNCATION)
                    if runtime.precision == 'float16':
                        vectors = torch.as_tensor(vectors, dtype=torch.float32)
                        vectors = torch.nn.functional.normalize(vectors, dim=1)
                    vectors = vectors.tolist()
                if not all(len(v) == 768 for v in vectors): raise ValueError('Dimensions invalides.')
                self.reply(200, {'vectors': vectors, 'seconds': time.monotonic() - start,'prompt_tokens':tokens})
            except EmbeddingInputTooLong as error:
                self.reply(400, {'error': 'input_too_long', 'index': error.index, 'tokens': error.tokens})
            except (ValueError, TypeError, KeyError): self.reply(400, {'error': 'Requête EG2 invalide.'})
            except Exception: self.reply(503, {'error': 'Échec du calcul EG2.'})
            finally: guard.release()

    server = EmbeddingHTTPServer(('127.0.0.1', port), Handler, capacity=8)
    server.daemon_threads = True
    server.serve_forever()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--model', required=True)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--threads', type=int, default=2)
    parser.add_argument('--parent',type=int,required=True)
    parser.add_argument('--parent-created',type=float,required=True)
    parser.add_argument('--device',choices=('cpu','cuda'),default='cpu')
    parser.add_argument('--gpu-uuid',default='')
    parser.add_argument('--batch-size',type=int,choices=range(1,5),default=4)
    parser.add_argument('--memory-limit-mib',type=int,default=2200)
    parser.add_argument('--minimum-free-mib',type=int,default=1024)
    parser.add_argument('--cpu-fallback',action='store_true')
    parser.add_argument('--fallback-reason',default='')
    parser.add_argument('--precision', choices=('float32', 'float16'), default='float32')
    args = parser.parse_args()
    token = os.environ.pop('FRED_EG2_TOKEN')
    serve(Path(args.model), token, args.port, args.threads,args.parent,args.parent_created,
          args.device,args.gpu_uuid,args.batch_size,args.memory_limit_mib,args.minimum_free_mib,
          args.cpu_fallback,args.fallback_reason,args.precision if args.device == 'cuda' else 'float32')
