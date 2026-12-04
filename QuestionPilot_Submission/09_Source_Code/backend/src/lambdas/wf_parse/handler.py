"""Workflow step 1: read the workbook and create one PENDING question per row (Implements F-24, F-31)."""
import boto3
from botocore.exceptions import ClientError

from common import config, store, workbook

_s3 = None


def s3():
    global _s3
    if _s3 is None:
        _s3 = boto3.client("s3")
    return _s3


def handler(event, context=None):
    qid = event["questionnaire_id"]
    item = store.table(config.T_QUESTIONNAIRES).get_item(Key={"questionnaire_id": qid})["Item"]
    data = s3().get_object(Bucket=config.env("QUESTIONNAIRES_BUCKET"), Key=f"uploads/{qid}/{item['filename']}")["Body"].read()
    rows = workbook.read_questions(data, item["sheet"], int(item["header_row"]), int(item["question_column"]))
    questions = store.table(config.T_QUESTIONS)
    for row, text in rows:
        try:  # keep finished rows when a failed questionnaire is restarted
            questions.put_item(Item={"questionnaire_id": qid, "row": row, "question_id": f"{qid}#{row}", "text": text, "category": "general",
                                     "status": "PENDING", "confidence": 0, "confidence_level": "LOW", "sources": []},
                               ConditionExpression="attribute_not_exists(questionnaire_id)")
        except ClientError as e:
            if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
    store.table(config.T_QUESTIONNAIRES).update_item(Key={"questionnaire_id": qid}, UpdateExpression="SET total_questions = :t, #s = :s",
                                                     ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":t": len(rows), ":s": "PROCESSING"})
    return {"questionnaire_id": qid, "rows": [r for r, _ in rows]}
