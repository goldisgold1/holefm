"""Explicit catalog capture only; ordinary saved planning never invokes this."""
from production_studio_recipe_candidate.service import StudioError


def descriptor():
    return {"name":"generation_studio_catalog_capture","description":"Explicitly capture the current native WaveSpeed model catalog once into an immutable connector-owned snapshot. Uses an existing approved owner key only after current original authority. Does not upload, generate, submit, refresh business/provider evidence or authorize spending.","inputSchema":{"type":"object","additionalProperties":False,"required":["expected_revision","request_id","owner_instruction"],"properties":{"expected_revision":{"type":"integer","minimum":0,"maximum":9007199254740990},"request_id":{"type":"string","pattern":"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$","maxLength":96},"owner_instruction":{"type":"string","minLength":1,"maxLength":500}}},"annotations":{"readOnlyHint":False,"destructiveHint":False,"idempotentHint":True,"openWorldHint":True},"securitySchemes":[{"type":"oauth2","scopes":["generation.read","generation.plan"]}]}


class StudioCatalogTools:
    def __init__(self,capture,*,enabled=False):self.capture,self.enabled=capture,enabled
    def call(self,p,args):
        if self.enabled is not True:raise StudioError("studio_catalog_tool_disabled")
        if not isinstance(args,dict) or set(args)!={"expected_revision","request_id","owner_instruction"}:raise StudioError("closed_studio_catalog_arguments_required")
        return self.capture.capture(p,args["expected_revision"],args["request_id"],args["owner_instruction"])
