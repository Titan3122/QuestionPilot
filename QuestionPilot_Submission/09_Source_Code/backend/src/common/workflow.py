"""Resume the paused Step Functions execution when the last review of a questionnaire is done (F-32)."""
import boto3
from botocore.exceptions import ClientError

from . import config, store

_sfn = None


def sfn():
    global _sfn
    if _sfn is None:
        _sfn = boto3.client("stepfunctions")
    return _sfn


def resume_if_ready(questionnaire_id: str) -> bool:
    """If no REVIEW task is open and the workflow is waiting, send task success. Safe to call repeatedly."""
    tbl = store.table(config.T_QUESTIONNAIRES)
    item = tbl.get_item(Key={"questionnaire_id": questionnaire_id}).get("Item")
    if not item or not item.get("task_token"):
        return False
    if store.open_tasks_for_questionnaire(questionnaire_id) > 0:
        return False
    token = item["task_token"]
    try:  # claim the token first so only one caller resumes the workflow
        tbl.update_item(Key={"questionnaire_id": questionnaire_id}, UpdateExpression="REMOVE task_token",
                        ConditionExpression="task_token = :t", ExpressionAttributeValues={":t": token})
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise
    try:
        sfn().send_task_success(taskToken=token, output="{}")
    except ClientError as e:
        if e.response["Error"]["Code"] not in ("TaskTimedOut", "InvalidToken", "TaskDoesNotExist"):
            raise
    return True
