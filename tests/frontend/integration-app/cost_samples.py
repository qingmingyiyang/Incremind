from datetime import datetime
import json
import os
from pathlib import Path
import sys


repository = Path(__file__).resolve().parents[3]
root = Path(sys.argv[1]).resolve(strict=True)
if not root.is_relative_to((repository / 'work').resolve()):
    raise ValueError('cost_samples_require_owned_work_directory')
sys.path.insert(0, str(repository))
from tests.memory_app.v2.test_server_product_composition import environment

isolated = environment(root, root)
isolated.update(CHRIPTMAS_DEPLOY='desktop', APPDATA=str(root / 'appdata'),
    CODEX_HOME=str(root / 'codex'), CLAUDE_CONFIG_DIR=str(root / 'claude'),
    TEMP=str(root / 'temp'), TMP=str(root / 'temp'), LITELLM_LOCAL_MODEL_COST_MAP='True')
for directory in ('bin', 'temp', 'profile', 'codex', 'claude', 'appdata', 'local'):
    (root / directory).mkdir(exist_ok=True)
isolated['PATH'] = str(root / 'bin')
os.environ.clear()
os.environ.update(isolated)
sys.path.insert(0, str(repository / 'src'))


def isolate(event, arguments):
    if event in {'socket.connect', 'socket.getaddrinfo', 'subprocess.Popen'}:
        raise RuntimeError('cost_read_model_external_activity_forbidden')


sys.addaudithook(isolate)
from backend.memory_app.model_config import ModelConfiguration
from backend.memory_app.v2.receipt_history import _record, public_row
from backend.security.secrets import InMemorySecretStore
from core.storage_provider import SQLiteStructuredRecordStore

records = SQLiteStructuredRecordStore(root / 'cost-samples.sqlite3')
models = ModelConfiguration(records, root, InMemorySecretStore())
configuration = {'provider': 'openai', 'base_url': 'https://api.deepseek.com',
    'model': 'deepseek-flash', 'revision': 0}
peak = models.model_prices('generation', configuration=configuration,
    at=datetime.fromisoformat('2026-11-19T10:00:00+08:00'))
off_peak = models.model_prices('generation', configuration=configuration,
    at=datetime.fromisoformat('2026-11-19T20:00:00+08:00'))
known = public_row(_record('component-sample', 'known-cost', '2026-10-01T18:03:04.123456Z',
    '问', usage={'input_tokens': 90, 'output_tokens': 20}, duration=12,
    costs=[{'currency': 'CNY', 'amount': '0.01234'}], status='completed'))
unknown = public_row(_record('component-sample', 'unknown-cost', None, '干活'))
zero_usage = public_row(_record('component-sample', 'zero-input', '2026-10-01T18:03:04.123456Z',
    '问', usage={'input_tokens': 0, 'output_tokens': 20}, duration=8))
for value in (known, unknown, zero_usage):
    value.update(materials=None, excluded=None, calls=[])
output = {'kind': 'production-read-model-component-inputs', 'model_calls': 0,
    'configuration': configuration, 'peak': peak, 'off_peak': off_peak,
    'known': known, 'unknown': unknown, 'zero_usage': zero_usage}
print(json.dumps(output, ensure_ascii=False))
