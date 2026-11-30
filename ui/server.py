"""Local UI and OpenAI-compatible bridge to the existing PneumaRX CLI.

No extra dependencies. Each query runs in a bounded, isolated subprocess;
the pipeline continues to own SQL execution and result presentation policy.
"""
import argparse
import errno
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from uuid import uuid4

HERE = Path(__file__).resolve().parent
DEMO_QUESTION = 'Among hospital admissions with a heart failure diagnosis, what percentage ended in death during that admission?'


class RequestError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def visible_result(outcome):
    # Never fall back to raw execution_result: a reviewer may have withheld it.
    presentation = outcome.get('presentation') or {}
    if presentation.get('disposition') == 'withheld':
        return None
    return presentation.get('result')


def answer_text(outcome):
    presentation = outcome.get('presentation') or {}
    figure2 = outcome.get('figure2_result') or {}
    parts = [f"PneumaRX · {outcome.get('status', 'unknown')}"]
    for value in [presentation.get('result_explanation'), presentation.get('explanation'),
                  figure2.get('reason'), outcome.get('reason')]:
        if value:
            parts.append(str(value))
    parts.extend(figure2.get('clarification_questions') or [])
    result = visible_result(outcome)
    if result is not None:
        parts.append('```json\n' + json.dumps(result.get('rows', []), ensure_ascii=False, default=str) + '\n```')
    parts.extend(presentation.get('limitations') or [])
    return '\n\n'.join(parts)


class Backend:
    def __init__(self, args):
        self.args = args
        self.lock = threading.Lock()

    def query(self, question):
        if not isinstance(question, str) or not question.strip() or len(question) > 12000:
            raise RequestError('Enter a question between 1 and 12,000 characters.')
        question = question.strip()
        if self.args.demo and question != DEMO_QUESTION:
            raise RequestError('Offline demo supports only the example question. Use live mode for other questions.')
        if not self.lock.acquire(blocking=False):
            raise RequestError('A query is already running. Wait for it to finish, then try again.', 409)
        try:
            with tempfile.TemporaryDirectory(prefix='pneumarx-ui-') as directory:
                output = Path(directory) / 'result.json'
                command = [str(self.args.python), str(self.args.project_root / 'main.py'),
                           'run', '--output', str(output)]
                if self.args.demo:
                    command += ['--demo', '--reviewer', 'sanity']
                else:
                    command += ['--question', question, '--db', str(self.args.db),
                                '--dataset', self.args.dataset, '--model', self.args.model,
                                '--reviewer', 'hybrid', '--allow-private-llm']
                    if self.args.env_file:
                        command += ['--env-file', str(self.args.env_file)]
                    if self.args.dataset_config:
                        command += ['--dataset-config', str(self.args.dataset_config)]
                try:
                    result = subprocess.run(command, cwd=self.args.project_root,
                                            capture_output=True, text=True,
                                            timeout=self.args.timeout,
                                            env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
                except subprocess.TimeoutExpired:
                    raise RequestError('The query timed out and was stopped. Try a more focused question.', 504)
                if not output.exists():
                    # Do not expose provider logs, credentials, or prompt contents.
                    reason = 'PneumaRX could not start. Check the model, API key, and database configuration.'
                    try:
                        summary = json.loads(result.stdout.strip().splitlines()[-1])
                        reason += ' (' + summary.get('error_type', 'setup_failure') + ')'
                    except (ValueError, IndexError, AttributeError):
                        pass
                    raise RequestError(reason, 502)
                return json.loads(output.read_text())
        finally:
            self.lock.release()


def handler_for(backend):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass  # Questions/results are not persisted in HTTP logs.

        def headers_for(self, status, content_type):
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'")

        def send_bytes(self, status, data, content_type):
            self.headers_for(status, content_type)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def send_json(self, status, value):
            self.send_bytes(status, json.dumps(value, ensure_ascii=False).encode(), 'application/json; charset=utf-8')

        def check_host(self):
            hostname = urlsplit('http://' + self.headers.get('Host', '')).hostname
            if hostname not in {'localhost', '127.0.0.1', '::1'}:
                raise RequestError('Only localhost is supported.', 403)

        def do_GET(self):
            try:
                self.check_host()
                path = urlsplit(self.path).path
                assets = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'),
                          '/style.css': ('style.css', 'text/css')}
                if path in assets:
                    filename, kind = assets[path]
                    return self.send_bytes(200, (HERE / filename).read_bytes(), kind + '; charset=utf-8')
                if path == '/api/config':
                    args = backend.args
                    return self.send_json(200, {'mode': 'demo' if args.demo else 'live',
                        'dataset': 'synthetic' if args.demo else args.dataset,
                        'model': 'Offline fixture' if args.demo else args.model,
                        'example': DEMO_QUESTION if args.demo else 'How many distinct hospital admissions are recorded?',
                        'timeout_seconds': args.timeout})
                if path == '/v1/models':
                    return self.send_json(200, {'object': 'list', 'data': [
                        {'id': 'pneumarx', 'object': 'model', 'created': 0, 'owned_by': 'local'}]})
                self.send_json(404, {'error': {'message': 'Not found'}})
            except RequestError as exc:
                self.send_json(exc.status, {'error': {'message': str(exc)}})

        def do_POST(self):
            try:
                self.check_host()
                # Local browser UI must be same-origin; server-side Open WebUI has no Origin.
                origin = self.headers.get('Origin')
                if origin and origin != 'http://' + self.headers.get('Host', ''):
                    raise RequestError('Cross-origin requests are not supported.', 403)
                if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
                    raise RequestError('Expected application/json.', 415)
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 100000:
                    raise RequestError('Request body is empty or too large.', 413)
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict):
                    raise RequestError('Expected a JSON object.')
                path = urlsplit(self.path).path
                if path == '/api/query':
                    return self.send_json(200, backend.query(payload.get('question')))
                if path != '/v1/chat/completions':
                    raise RequestError('Not found', 404)
                if payload.get('model', 'pneumarx') != 'pneumarx':
                    raise RequestError('Choose the pneumarx model.')
                messages = payload.get('messages')
                if not isinstance(messages, list) or not messages or not all(isinstance(m, dict) for m in messages):
                    raise RequestError('Expected a non-empty messages array.')
                # PneumaRX treats questions independently. Do not imply conversational memory.
                question = next((m.get('content') for m in reversed(messages) if m.get('role') == 'user'), None)
                outcome = backend.query(question)
                content = answer_text(outcome)
                base = {'id': 'chatcmpl-' + uuid4().hex, 'created': int(time.time()), 'model': 'pneumarx'}
                if payload.get('stream'):
                    chunks = [dict(base, object='chat.completion.chunk', choices=[
                        {'index': 0, 'delta': {'role': 'assistant', 'content': content}, 'finish_reason': None}]),
                        dict(base, object='chat.completion.chunk', choices=[
                        {'index': 0, 'delta': {}, 'finish_reason': 'stop'}])]
                    data = ''.join('data: ' + json.dumps(c, ensure_ascii=False) + '\n\n' for c in chunks)
                    return self.send_bytes(200, (data + 'data: [DONE]\n\n').encode(), 'text/event-stream; charset=utf-8')
                return self.send_json(200, dict(base, object='chat.completion', choices=[
                    {'index': 0, 'message': {'role': 'assistant', 'content': content}, 'finish_reason': 'stop'}]))
            except RequestError as exc:
                self.send_json(exc.status, {'error': {'message': str(exc)}})
            except (ValueError, TypeError):
                self.send_json(400, {'error': {'message': 'Invalid request JSON or field type.'}})
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as exc:
                print('UI request failed:', type(exc).__name__, flush=True)
                self.send_json(500, {'error': {'message': 'The query service encountered an error. Check the backend configuration and try again.'}})
    return Handler


def parse_args(argv=None):
    # Load the project's configuration before resolving CLI defaults. Do not
    # source .env as a shell script or override explicitly exported variables.
    from dotenv import load_dotenv

    bootstrap = argparse.ArgumentParser(add_help=False)
    bootstrap.add_argument('--project-root', type=Path, default=HERE.parent)
    bootstrap.add_argument('--env-file', type=Path)
    early, _ = bootstrap.parse_known_args(argv)
    root = early.project_root.expanduser().resolve()

    def project_path(value):
        path = Path(value).expanduser()
        return (path if path.is_absolute() else root / path).absolute()

    env_file = project_path(early.env_file) if early.env_file else root / '.env'
    if early.env_file and not env_file.is_file():
        bootstrap.error('--env-file does not exist')
    inherited = set(os.environ)
    load_dotenv(env_file, override=False)

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-root', type=Path, default=HERE.parent)
    parser.add_argument('--python', type=Path)
    parser.add_argument('--port', type=int, default=os.getenv('PNEUMARX_UI_PORT') or '8765')
    parser.add_argument('--demo', action='store_true', help='Synthetic fixture only; no API calls')
    parser.add_argument('--db', type=Path, default=os.getenv('PNEUMARX_DB') or 'data/mimic_iii/mimic_iii.db')
    parser.add_argument('--dataset', default=os.getenv('PNEUMARX_DATASET') or 'mimic_iii')
    parser.add_argument('--dataset-config', type=Path, default=os.getenv('PNEUMARX_DATASET_CONFIG') or None)
    parser.add_argument('--env-file', type=Path)
    parser.add_argument('--model', default=os.getenv('FIGURE3_LLM_MODEL') or os.getenv('LLM_PATH') or 'gpt-6.1-terra')
    parser.add_argument('--timeout', type=int, default=os.getenv('PNEUMARX_QUERY_TIMEOUT') or '600')
    parser.add_argument('--check-config', action='store_true', help='Print effective configuration without credentials or model calls')
    args = parser.parse_args(argv)
    args.project_root = root
    args.env_file = env_file
    args.python = project_path(args.python or '.venv/bin/python')
    args.db = project_path(args.db)
    if args.dataset_config:
        args.dataset_config = project_path(args.dataset_config)
    key_name = 'AZURE_OPENAI_API_KEY' if os.getenv('USE_AZURE_LLM', 'true').lower() == 'true' else 'OPENAI_API_KEY'
    args.provider = 'azure' if key_name.startswith('AZURE') else 'openai'
    args.api_key_configured = bool(os.getenv(key_name))
    args.api_key_source = ('process environment' if key_name in inherited else str(env_file)) if args.api_key_configured else 'missing'
    if not (args.project_root / 'main.py').is_file() or not args.python.is_file():
        parser.error('PneumaRX main.py or .venv/bin/python is missing; install the backend first.')
    if args.timeout < 1:
        parser.error('--timeout must be positive')
    if not 1 <= args.port <= 65535:
        parser.error('--port must be between 1 and 65535')
    if not args.demo and not args.check_config and not args.db.is_file():
        parser.error('Database does not exist; pass --db or use --demo.')
    if args.dataset_config and not args.dataset_config.is_file():
        parser.error('--dataset-config does not exist')
    return args


def config_summary(args):
    return {'env_file': str(args.env_file), 'env_file_exists': args.env_file.is_file(),
            'mode': 'demo' if args.demo else 'live', 'provider': args.provider,
            'model': args.model, 'api_key_configured': args.api_key_configured,
            'api_key_source': args.api_key_source, 'database': str(args.db),
            'database_exists': args.db.is_file(), 'dataset': args.dataset,
            'dataset_config': str(args.dataset_config) if args.dataset_config else None,
            'url': f'http://127.0.0.1:{args.port}', 'timeout_seconds': args.timeout}


def main():
    args = parse_args()
    if args.check_config:
        print(json.dumps(config_summary(args), indent=2))
        return 0
    try:
        server = ThreadingHTTPServer(('127.0.0.1', args.port), handler_for(Backend(args)))
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
        print(f'Port {args.port} is already in use. Open http://127.0.0.1:{args.port} '
              f'or stop the existing server. To use another port: sh ui/start.sh --port {args.port + 1 if args.port < 65535 else 8765}')
        return 1
    print(f'PneumaRX UI: http://127.0.0.1:{server.server_port} ({"demo" if args.demo else "live"})', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    raise SystemExit(main())
