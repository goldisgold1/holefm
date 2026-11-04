"""Compact mutation acknowledgments; native data/history remain untouched."""
def project(data,kind):
    result={k:data[k] for k in ('ok','revision','replayed') if k in data}
    if kind=='task':
        task=data.get('task') or {}
        keys=('id','owner','owner_label','title','details','status','scheduled_date','scheduled_origin','source_key','links','done_evidence','done_at','updated_at','archived')
        result['task']={k:task[k] for k in keys if k in task}
        result['history_count']=len(task.get('history') or [])
        for key,limit in [('title',300),('details',10000),('done_evidence',4000)]:
            value=result['task'].get(key)
            if isinstance(value,str) and len(value)>limit:
                result['task'][key]=value[:limit];result.setdefault('response_fields_truncated',[]).append(key)
    elif kind=='account':
        result.update({k:data[k] for k in ('profile_id','label','enrolled','can_enroll','cooldown','status') if k in data})
        checks=[]
        for row in data.get('checks') or []:
            item={k:row[k] for k in ('id','label','confirmed','checked_at','evidence') if k in row}
            if isinstance(item.get('evidence'),str) and len(item['evidence'])>2000:item['evidence']=item['evidence'][:2000];item['response_evidence_truncated']=True
            checks.append(item)
        result['checks']=checks[:20];result['history_count']=len(data.get('history') or [])
        result['qualification_decision_modified']=False
    elif kind=='test':
        result.update({k:data[k] for k in ('test_id','name','profile_id','planned_start','archived','workflow_status','workflow_phase','workflow_label','workflow_source','can_change_workflow','can_reassign') if k in data})
        result['history_count']=len(data.get('history') or []);result['evidence_scoring_modified']=False
    else:raise ValueError('Unsupported fixed mutation projection')
    result['response_projection']='compact acknowledgment; native detail/history are preserved'
    return result
