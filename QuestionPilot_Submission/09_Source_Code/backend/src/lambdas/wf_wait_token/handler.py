"""Workflow step 3: pause until every review task is resolved (waitForTaskToken) (Implements F-30, F-32)."""
from common import config, store, workflow


def handler(event, context=None):
    qid, token = event["questionnaire_id"], event["token"]
    store.table(config.T_QUESTIONNAIRES).update_item(Key={"questionnaire_id": qid}, UpdateExpression="SET #s = :s, task_token = :t",
                                                     ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":s": "IN_REVIEW", ":t": token})
    workflow.resume_if_ready(qid)  # nothing to review (or all done already): continue at once
    return {"waiting": True}
