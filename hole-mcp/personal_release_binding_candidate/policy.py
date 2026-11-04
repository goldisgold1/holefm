"""Reuse closed personal options, with runtime pins at actual release paths."""
import json
from pathlib import Path

from personal_runtime_candidate.policy import PERSONAL, SOCKETS, options, existing_accounts, private_client, pin_node
from personal_runtime_candidate.leases import code_check
from task_bridge_transport_candidate.clients import ReviewedSources
from .binding import ROOT, check_native_package


def reviewed_guard(value):
    required = json.loads(Path(__file__).with_name('required-runtime-files.json').read_text(encoding='utf-8'))
    reviewed = ReviewedSources(ROOT, value['runtime_pins'], required=required)
    def verify():
        check_native_package()
        reviewed()
    def guard():
        code_check(('actual-personal-release', id(reviewed)), verify)
    guard()
    return guard
