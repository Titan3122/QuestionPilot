"""Workflow error handler: mark the questionnaire FAILED with a readable message so the user can restart it."""
from common import config, store


def handler(event, context=None):
    err = event.get("error") or {}
    msg = (err.get("Cause") or err.get("Error") or "The workflow failed")[:300]
    store.table(config.T_QUESTIONNAIRES).update_item(Key={"questionnaire_id": event["questionnaire_id"]}, UpdateExpression="SET #s = :s, #e = :e",
                                                     ExpressionAttributeNames={"#s": "status", "#e": "error"}, ExpressionAttributeValues={":s": "FAILED", ":e": msg})
    return {"failed": True}
