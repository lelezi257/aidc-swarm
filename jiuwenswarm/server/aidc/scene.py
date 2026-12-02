"""Turn an explicitly mapped, shareable observation into a scoped object. Never infer causality."""
from jiuwenswarm.server.aidc.artifacts import public_result


def observation(tenant, server, binding, shared):
    schema=binding.get("scene_fields")
    if not isinstance(schema,dict):
        return None
    values=public_result(shared,schema)
    if not all(isinstance(values.get(k),str) and values[k].strip() for k in ("site","object","signal","sampled_at")) or "value" not in values:
        return None
    return {**values,"tenant":tenant,"source":server}


def quality(binding,fact,now):
    """Validate a declared source time and identity. Keep the original for investigation."""
    from datetime import datetime
    rule=binding.get("observation_check")
    if not rule:
        return None
    if not fact:
        return "missing_observation"
    if any(fact.get(key)!=rule[key] for key in ("site","object") if key in rule):
        return "wrong_object"
    if "max_age_seconds" in rule:
        try:
            sample=datetime.fromisoformat(fact["sampled_at"].replace("Z","+00:00"))
            if sample.tzinfo is None or not 0<=now-sample.timestamp()<=float(rule["max_age_seconds"]):
                return "wrong_time"
        except (AttributeError,ValueError,TypeError):
            return "wrong_time"
    return None
