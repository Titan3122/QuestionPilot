"""Workflow step 4: write the answers into a copy of the workbook and mark the questionnaire COMPLETED (Implements F-32)."""
import boto3
from boto3.dynamodb.conditions import Key

from common import config, store, workbook

_s3 = None


def s3():
    global _s3
    if _s3 is None:
        _s3 = boto3.client("s3")
    return _s3


def handler(event, context=None):
    qid = event["questionnaire_id"]
    tbl = store.table(config.T_QUESTIONNAIRES)
    item = tbl.get_item(Key={"questionnaire_id": qid})["Item"]
    bucket = config.env("QUESTIONNAIRES_BUCKET")
    data = s3().get_object(Bucket=bucket, Key=f"uploads/{qid}/{item['filename']}")["Body"].read()
    answers, start = {}, None
    while True:
        res = store.table(config.T_QUESTIONS).query(KeyConditionExpression=Key("questionnaire_id").eq(qid), **({"ExclusiveStartKey": start} if start else {}))
        for q in res["Items"]:
            if q.get("answer"):
                answers[int(q["row"])] = q["answer"]
        start = res.get("LastEvaluatedKey")
        if not start:
            break
    out = workbook.write_answers(data, item["sheet"], int(item["header_row"]), int(item["answer_column"]) if item.get("answer_column") else None, answers)
    key = f"exports/{qid}/{item['name']}-answered.xlsx"
    s3().put_object(Bucket=bucket, Key=key, Body=out, ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    tbl.update_item(Key={"questionnaire_id": qid}, UpdateExpression="SET #s = :s, completed_at = :t, export_key = :k",
                    ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":s": "COMPLETED", ":t": store.now(), ":k": key})
    return {"export_key": key, "answers": len(answers)}
