"""Fixed native Kie lifecycle using an existing operator-authorised client.

No client/key constructor, environment read, generic URL/HTTP API, callback,
polling loop or retry is exposed. Runtime must supply its reviewed existing
native KieClient instance only after explicit credential/account reuse approval.
"""
import inspect
from pathlib import Path
import re

from .contracts import require,WorkflowError

BASE="https://api.kie.ai/api/v1"
MODELS=frozenset({"wan/3-0-video","bytedance/seedance-2"})


class NativeKieTransport:
    def __init__(self,native_client,sources,*,enabled=False,fixture_transport=False):
        self.client,self.sources,self.enabled,self.fixture=native_client,sources,enabled,fixture_transport
        require(type(enabled) is bool and type(fixture_transport) is bool,"explicit_native_kie_configuration_required")

    def _ready(self):
        require(self.enabled is True,"native_kie_transport_disabled")
        self.sources.check()
        expected=self.sources.get("clients/kie_client.py","KieClient")
        if self.sources.fixture_only:
            require(self.fixture is True and type(self.client) is expected,"fixture_native_kie_transport_required")
        else:
            require(self.fixture is False and self.sources.root is not None,"reviewed_native_kie_client_required")
            try:
                path=Path(inspect.getfile(type(self.client))).resolve()
                require(path==self.sources.root/"clients/kie_client.py" and type(self.client).__name__=="KieClient",
                        "reviewed_native_kie_client_required")
                for name in ("create_task","get_task","_request"):
                    method=getattr(self.client,name)
                    require(getattr(method,"__self__",None) is self.client and
                            Path(method.__func__.__code__.co_filename).resolve()==path,"reviewed_native_kie_method_required")
            except (TypeError,AttributeError,OSError):raise WorkflowError("reviewed_native_kie_client_required") from None
        require(getattr(self.client,"base",None)==BASE and getattr(self.client,"nsfw_checker_default",None) is False,
                "fixed_native_kie_destination_policy_required")

    def create_task(self,payload,*,model):
        self._ready()
        require(model in MODELS and isinstance(payload,dict),"fixed_native_kie_model_required")
        checked=self.sources.get("clients/kie_client.py","KieClient").validate_input(payload,model=model)
        require(checked==payload and checked.get("nsfw_checker") is False,"exact_native_kie_payload_required")
        try:
            result=self.client.create_task(payload,callback_url=None,dry_run=False,model=model)
            task_id=result.get("task_id")
            require(isinstance(task_id,str) and re.fullmatch(r"[A-Za-z0-9_-]{1,192}",task_id),"native_kie_task_id_missing")
            return {"task_id":task_id}
        except Exception:raise WorkflowError("native_kie_submit_reply_unavailable_reconcile") from None

    def get_task(self,saved_id):
        self._ready()
        require(isinstance(saved_id,str) and re.fullmatch(r"[A-Za-z0-9_-]{1,192}",saved_id),"saved_native_kie_task_id_required")
        try:
            value=self.client.get_task(saved_id)
            require(isinstance(value,dict),"native_kie_record_info_required")
            if value.get("taskId") is not None:require(value["taskId"]==saved_id,"native_kie_task_identity_changed")
            # No raw provider error/body/key/account material crosses the bridge.
            return {k:value[k] for k in ("taskId","state","resultJson") if k in value}
        except Exception:raise WorkflowError("native_kie_record_info_unavailable") from None
