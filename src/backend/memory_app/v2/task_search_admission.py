import json

from backend.recognition import RecognitionConflict
from core.ai_kernel.product_admission import MANIFEST_KIND


KIND = 'task-search-parent-v1'
FIELDS = {'schema_version', 'producer', 'parent_turn_id', 'question', 'key', 'manifest_ref',
          'model_request_id', 'step_id'}
TERMINALS = {'turn.completed', 'turn.failed', 'turn.cancelled'}
TASK_FIELDS = FIELDS
_FIELDS = {'schema_version', 'producer', 'parent_turn_id', 'round', 'question', 'key', 'input_ref',
           'binding_ref', 'result_ref', 'model_request_id', 'receipt_ref'}
_QUESTION_FIELDS = {'schema_version', 'producer', 'parent_turn_id', 'question', 'key', 'manifest_ref'}


def validate_search_input_value(value):
    if isinstance(value, dict) and value.get('producer') == 'task':
        if (set(value) != TASK_FIELDS or type(value['schema_version']) is not int or value['schema_version'] != 1
                or any(not isinstance(value[key], str) or not value[key] for key in TASK_FIELDS - {'schema_version'})):
            raise RecognitionConflict('shared_search_input_changed')
        return
    fields = _QUESTION_FIELDS if isinstance(value, dict) and value.get('producer') == 'question' else _FIELDS
    if (not isinstance(value, dict) or set(value) != fields
            or type(value['schema_version']) is not int or value['schema_version'] != 1
            or any(not isinstance(value[key], str) or not value[key]
                for key in fields - {'schema_version', 'round'})
            or fields == _FIELDS and (value['producer'] != 'rag-decision'
                or type(value['round']) is not int or value['round'] < 1
                or value['key'] != value['parent_turn_id'] + ':rag:' + str(value['round']))
            or fields == _QUESTION_FIELDS and value['key'] != value['parent_turn_id']):
        raise RecognitionConflict('shared_search_input_changed')


def validate_search_input_shape(request, value):
    validate_search_input_value(value)
    if (value['parent_turn_id'] == request['turn_id']
            or request['desired_outcome'] != 'web.search' or request['input']['text'] != value['question']):
        raise RecognitionConflict('shared_search_input_changed')


def _task_text(request):
    try:
        text = json.loads(request['input']['text'])['task']
    except (KeyError, TypeError, ValueError):
        raise RecognitionConflict('task_search_input_changed') from None
    if not isinstance(text, str) or not text.strip():
        raise RecognitionConflict('task_search_input_changed')
    return text


def read_task_search_parent(snapshot, value, *, live=False):
    parent = value['parent_turn_id']
    request = snapshot.get_request(parent)
    manifest = snapshot.get_immutable_payload(parent, MANIFEST_KIND)
    if (request is None or request['desired_outcome'] != 'project.task' or manifest is None
            or manifest[0] != value['manifest_ref'] or request.get('agent_binding', {}).get('parent_run_id')
            or request.get('policy_versions', {}).get('search') not in {'@1', '@2'}
            or _task_text(request) != value['question'] or value['key'] != parent + ':task-search'):
        raise RecognitionConflict('task_search_parent_changed')
    events = tuple(snapshot.events_after(parent))
    accepted = [event for event in events if event['type'] == 'turn.accepted']
    requested = [event for event in events if event['type'] == 'model.requested'
                 and event['correlation'].get('model_request_id') == value['model_request_id']]
    if (len(accepted) != 1 or len(requested) != 1
            or requested[0]['correlation'].get('step_id') != value['step_id']
            or requested[0]['correlation'].get('tool_call_id') is not None
            or requested[0]['sequence'] <= accepted[0]['sequence']
            or requested[0]['data'].get('model_call_purpose') != 'primary'):
        raise RecognitionConflict('task_search_parent_changed')
    if live and (any(event['type'] == 'model.requested' and event['correlation'].get('tool_call_id') is None
            and event['sequence'] > requested[0]['sequence'] for event in events)
            or any(event['type'] in TERMINALS for event in events)):
        raise RecognitionConflict('task_search_parent_closed')
    return request


class TaskSearchAdmission:
    def __init__(self, records, request, execution_control):
        from .search import _native_search_snapshot

        parent = request['turn_id']
        if (execution_control is None or execution_control.turn_id != parent
                or execution_control.purpose != 'primary'):
            raise RecognitionConflict('task_search_control_changed')
        snapshot = _native_search_snapshot(records, parent)
        manifest = snapshot.get_immutable_payload(parent, MANIFEST_KIND)
        if manifest is None:
            raise RecognitionConflict('task_search_parent_changed')
        self.records, self.request, self.control = records, request, execution_control
        bundle = snapshot.restore_admission(request)
        self.shared = any(item.kind == 'material-origin-v1' for item in bundle.items)
        self.question, self.key = _task_text(request), parent + ':task-search'
        self.fact = {'schema_version': 1, 'producer': 'task', 'parent_turn_id': parent,
                     'question': self.question, 'key': self.key, 'manifest_ref': manifest[0],
                     'model_request_id': execution_control.model_request_id, 'step_id': execution_control.step_id}
        self.validate()

    def validate(self):
        from .search import _native_search_snapshot

        self.control.checkpoint()
        parent = self.request['turn_id']
        snapshot = _native_search_snapshot(self.records, parent)
        if read_task_search_parent(snapshot, self.fact, live=True) != self.request:
            raise RecognitionConflict('task_search_parent_changed')
