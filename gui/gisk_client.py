"""Cliente HTTP para o núcleo geoespacial GIS-K (sem duplicação de algoritmos no PARALAXE)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class GiskClient:
    def __init__(self, base_url: str | None = None, token: str | None = None, token_file: Path | None = None):
        self.base_url = (base_url or os.environ.get('GISK_URL') or 'http://127.0.0.1:8098').rstrip('/')
        self._token = token
        self._token_file = token_file

    def token(self) -> str:
        if self._token:
            return self._token
        env_tok = os.environ.get('GISK_API_TOKEN', '').strip()
        if env_tok:
            return env_tok
        if self._token_file and self._token_file.is_file():
            return self._token_file.read_text(encoding='utf-8').strip()
        for candidate in (
            Path.home() / '.config' / 'gisk' / 'api.token',
            Path('/tmp/gisk_api_token'),
        ):
            if candidate.is_file():
                return candidate.read_text(encoding='utf-8').strip()
        return ''

    def request_json(self, method: str, path: str, payload: dict | None = None, timeout: float = 30.0) -> tuple[int, dict]:
        url = f'{self.base_url}{path}'
        headers = {'Accept': 'application/json'}
        tok = self.token()
        if tok:
            headers['Authorization'] = f'Bearer {tok}'
        data = None
        if payload is not None:
            data = json.dumps(payload).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        req = Request(url, data=data, headers=headers, method=method)
        try:
            with urlopen(req, timeout=timeout) as resp:
                return resp.status, json.loads(resp.read().decode('utf-8'))
        except HTTPError as err:
            raw = err.read().decode('utf-8', errors='replace')
            try:
                return err.code, json.loads(raw)
            except json.JSONDecodeError:
                return err.code, {'error': 'HTTP_ERROR', 'message': raw}
        except URLError as err:
            return 503, {'error': 'GISK_UNAVAILABLE', 'message': f'GIS-K indisponível: {err.reason}'}

    def download_bytes(self, artifact_id: str, timeout: float = 60.0) -> tuple[int, bytes, str]:
        url = f'{self.base_url}/v1/artifacts/{artifact_id}/download'
        headers = {}
        tok = self.token()
        if tok:
            headers['Authorization'] = f'Bearer {tok}'
        req = Request(url, headers=headers, method='GET')
        try:
            with urlopen(req, timeout=timeout) as resp:
                disp = resp.headers.get('Content-Disposition', '')
                return resp.status, resp.read(), disp
        except HTTPError as err:
            return err.code, err.read(), ''
        except URLError as err:
            return 503, str(err.reason).encode('utf-8'), ''
