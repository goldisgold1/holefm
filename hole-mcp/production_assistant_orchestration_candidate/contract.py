"""Explicit unverified-observation policy, distinct from the sealed verified lane."""
import hashlib
import json
import re

MODEL = 'alibaba/wan-3.0/reference-to-video'
RUN = 'mcp__codex_apps__wavespeed_private_connector_run_model'
POLL = 'mcp__codex_apps__wavespeed_private_connector_get_prediction'
UPLOAD = 'mcp__codex_apps__wavespeed_private_connector_upload_file'
PRICE = 'mcp__codex_apps__wavespeed_private_connector_get_price'
SCHEMA = 'owned-c5-assistant-wan-handoff.v2'
POLICY = 'assistant_observed_inputs_v1'
ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,191}$')

class Hold(ValueError):
    def __init__(self, code): self.code = code; super().__init__(code)

def require(value, code):
    if not value: raise Hold(code)

def canonical(value): return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
def digest(value): return hashlib.sha256(canonical(value).encode()).hexdigest()
def hashed(value): return hashlib.sha256(value).hexdigest()
def identifier(value): require(isinstance(value, str) and ID.fullmatch(value), 'invalid_handoff_identifier'); return value
def exact(value, keys): require(isinstance(value, dict) and set(value) == set(keys), 'invalid_handoff_fields')
def public_child(row):
    return {key: row.get(key) for key in ('ec_id', 'child_id', 'input_digest', 'request_digest', 'state', 'prediction_id', 'output_sha256')}
